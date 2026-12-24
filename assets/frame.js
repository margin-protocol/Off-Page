/* 偶然成像 FRAME / SHUFFLE：通用抽卡引擎。
   這支程式不寫死任何一張卡。卡片、牌組、標籤都在 assets/frame/*.json，
   由 scripts/frame_decks.py 從設計部的試算表產生。新增牌組只要改資料，不用改這裡。

   抽卡規則（跟試算表「說明」頁一致）：
   A. 人物檔案的禁止標籤優先權最高：卡片的提供標籤碰到就不會抽出來。
   B. 情境卡第一張抽；它的固定欄位（場景、姿態、光影、服裝、道具、神情）直接用，不再抽。
   C. 其他類別依序抽，只從跟目前牌面相容的卡裡挑（全部符合／任一符合／排除條件）。
   D. 隱藏卡約 3% 機率取代情境卡：不受世界觀標籤限制，但遵守模式和人物禁止事項。 */
(function(){
  'use strict';
  const DATA = 'assets/frame/';
  const KEY = 'frame-shuffle-v1';
  const SECRET_RATE = 0.03;
  const MAX_PEOPLE = 6;
  const reduce = matchMedia('(prefers-reduced-motion: reduce)');
  const $ = s => document.querySelector(s);
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

  // 類別：代號、中文、英文。順序就是進階模式的牌面順序
  const CATS = [
    ['situation','情境','SCENARIO'], ['relation','關係','RELATION'], ['emotion','情緒','EMOTION'],
    ['pose','姿態','POSE'], ['expression','神情','EXPRESSION'], ['wardrobe','服裝','WARDROBE'], ['prop','道具','PROP'],
    ['scene','場景','LOCATION'], ['composition','構圖','COMPOSITION'], ['camera','鏡頭','CAMERA'],
    ['lighting','光影','LIGHTING'], ['medium','媒材','MEDIUM']
  ];
  // 種族 AU：附加卡，開關打開時每位角色各抽一張（格子代號 origin0、origin1…）
  const ORIGIN = {zh:'種族', en:'ORIGIN'};
  const catOf = slot => /^origin\d+$/.test(slot) ? 'origin' : slot;
  const CAT = Object.fromEntries(CATS.map(([k,zh,en]) => [k, {zh, en}]).concat([['origin', ORIGIN]]));
  const EN_LABEL = {origin:'Species AU', situation:'Scenario', relation:'Relationship', emotion:'Emotion', pose:'Pose', expression:'Expression', wardrobe:'Wardrobe', prop:'Prop', scene:'Location', composition:'Composition', camera:'Camera', lighting:'Lighting', medium:'Medium'};
  // 抽的順序：情境 → 場景 → 姿態 → 其他（需要場地的卡要等場景先出來）
  const DRAW_ORDER = ['situation','scene','pose','relation','emotion','expression','wardrobe','prop','composition','camera','lighting','medium'];
  const MODE = {solo:['獨幕','SOLO'], duet:['雙幕','DUET'], group:['群像','ENSEMBLE']};
  const FORBID_GROUPS = ['神情','人物接觸','動作'];
  const LETTERS = 'ABCDEF';

  const S = {   // 會存進 localStorage 的狀態
    people: [{name:'',height:'',look:'',forbid:[]},{name:'',height:'',look:'',forbid:[]}],
    deck: '', level: 'simple', quick: false, lang: 'zh', ratio: '3:4', origin: false,
    pins: {},     // 抽之前先指定的卡 {relation:id, origin0:id…}
    hand: null    // {slots:[cat…], cards:{cat:{id, locked, fixed, open}}}
  };
  let META = null, CARDS = [], SECRETS = [], BYID = {};
  const loaded = new Set();
  const recent = {};   // 每一類最近抽過的編號，避免連續重複

  /* ---------- 小工具 ---------- */
  function toast(msg){ const t=$('#toast'); t.textContent=msg; t.classList.add('show'); clearTimeout(toast.t); toast.t=setTimeout(()=>t.classList.remove('show'),1800); }
  function copyText(text, ok){
    const fallback = () => { const a=document.createElement('textarea'); a.value=text; a.style.position='fixed'; a.style.opacity='0'; document.body.appendChild(a); a.select(); try{ document.execCommand('copy'); toast(ok); }catch(e){ toast('複製失敗，請手動選取'); } a.remove(); };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(()=>toast(ok), fallback); else fallback();
  }
  function save(){ try{ localStorage.setItem(KEY, JSON.stringify(S)); }catch(e){} }
  function load(){
    try{
      const d = JSON.parse(localStorage.getItem(KEY) || 'null'); if (!d) return;
      if (Array.isArray(d.people) && d.people.length) S.people = d.people.slice(0, MAX_PEOPLE).map(p => ({name:String(p.name||''), height:String(p.height||''), look:String(p.look||''), forbid:Array.isArray(p.forbid)?p.forbid.map(String):[]}));
      ['deck','level','lang','ratio'].forEach(k => { if (typeof d[k] === 'string') S[k] = d[k]; });
      S.quick = !!d.quick; S.origin = !!d.origin;
      if (d.pins && typeof d.pins === 'object') Object.keys(d.pins).forEach(k => { if (typeof d.pins[k] === 'string') S.pins[k] = d.pins[k]; });
      if (d.hand && Array.isArray(d.hand.slots) && d.hand.cards && typeof d.hand.cards === 'object') S.hand = d.hand;
    }catch(e){}
  }
  const pick = arr => arr[Math.floor(Math.random()*arr.length)];
  const mode = () => S.people.length >= 3 ? 'group' : S.people.length === 2 ? 'duet' : 'solo';
  const today = () => new Date().toISOString().slice(0,10);
  const deckOf = code => META.decks.find(d => d.code === code);
  const deckLive = d => (!d.from || d.from <= today()) && (!d.to || today() <= d.to);
  const deckReady = d => d.mix ? META.decks.some(x => !x.mix && !x.addon && x.count > 0) : d.count > 0;
  const addonDecks = () => META.decks.filter(d => d.addon && d.count > 0 && deckLive(d));

  /* ---------- 資料 ---------- */
  async function getJSON(name){ const r = await fetch(DATA + name, {cache:'no-cache'}); if (!r.ok) throw new Error(name); return r.json(); }
  function deckFiles(code){
    const d = deckOf(code), addons = addonDecks().map(x => x.code);
    return ['ALL'].concat(d && d.mix ? META.files.filter(f => f !== 'ALL' && !addons.includes(f)) : [code]).concat(S.origin ? addons : []).filter(f => META.files.includes(f));
  }
  // 這副牌要用的字先在背景抓好，翻牌時才不會先閃過別的字型：排一行看不見的字，瀏覽器就會去下載缺的字型檔
  function warmFont(weight, lines){
    const el = document.createElement('span');
    el.setAttribute('aria-hidden', 'true');
    el.style.cssText = 'position:absolute;top:0;left:0;width:0;height:0;overflow:hidden;visibility:hidden;font-size:1px;font-weight:' + weight;
    el.textContent = [...new Set(lines.join(''))].join('');
    document.body.append(el); el.offsetWidth; el.remove();
  }
  async function ensureDeck(code){
    const d = deckOf(code);
    const addons = addonDecks().map(x => x.code);
    const files = deckFiles(code);
    await Promise.all(files.filter(f => !loaded.has(f)).map(async f => {
      const list = await getJSON('cards-' + f + '.json');
      loaded.add(f);
      list.forEach(c => { c.modes=c.modes||[]; c.tags=c.tags||[]; c.all=c.all||[]; c.any=c.any||[]; c.ex=c.ex||[]; CARDS.push(c); BYID[c.id]=c; });
      warmFont(700, list.map(c => c.name || c.text));
      warmFont(400, list.map(c => (c.name ? c.text : '') + (c.prompt || '')));
    }));
  }

  /* ---------- 規則 ---------- */
  function slotsFor(level, m){
    const base = level === 'advanced' ? CATS.map(c => c[0]).filter(k => !(k === 'relation' && m === 'solo'))
      : ['situation', m === 'solo' ? 'expression' : 'relation', 'pose', 'scene', 'camera', 'lighting'];
    return S.origin && META && addonDecks().length ? base.concat(S.people.map((p, i) => 'origin' + i)) : base;
  }
  const forbidden = () => new Set(S.people.flatMap(p => p.forbid || []));
  function poolFor(cat){
    const d = deckOf(S.deck);
    if (cat === 'origin') return CARDS.filter(c => c.cat === 'origin');
    return CARDS.filter(c => c.cat === cat && (c.deck === 'ALL' || c.deck === S.deck || (d && d.mix && !(deckOf(c.deck) || {}).addon)));
  }
  // 這張卡跟這些卡放在一起，條件都成立嗎？（每張卡的需要都要被滿足，排除條件兩邊都要看）
  function fits(card, others, ctx){
    if (card.modes.length && !card.modes.includes(ctx.mode)) return false;
    if (card.tags.some(t => ctx.forbid.has(t))) return false;
    const group = others.concat([card]).filter(c => !c.secret);
    if (card.secret) return true;   // 隱藏卡不受世界觀標籤限制
    const tags = new Set(group.flatMap(c => c.tags));
    for (const c of group){
      if (c.ex.some(t => tags.has(t) && !c.tags.includes(t))) return false;
      if (c.all.some(t => !tags.has(t))) return false;
      if (c.any.length && !c.any.some(t => tags.has(t))) return false;
    }
    return true;
  }
  function choose(cands, cat){
    if (!cands.length) return null;
    const seen = recent[cat] || [];
    const fresh = cands.filter(c => !seen.includes(c.id));
    const c = pick(fresh.length ? fresh : cands);
    const keep = Math.max(1, Math.min(8, Math.floor(cands.length / 2)));
    recent[cat] = [c.id].concat(seen.filter(x => x !== c.id)).slice(0, keep);
    return c;
  }
  // 情境卡固定欄位 → 假卡片（只用來顯示和組指令）
  function fixedCard(sit, cat){
    return {id: sit.id + '#' + cat, cat, text: sit.fix[cat], prompt: sit.fix[cat], tags:[], all:[], any:[], ex:[], modes:[], fixedBy: sit};
  }
  function resolveCard(entry){
    if (!entry) return null;
    if (entry.secret) return SECRETS.find(s => s.id === entry.id) || null;
    if (entry.fixed){ const sit = BYID[entry.fixed]; return sit && sit.fix && sit.fix[entry.cat] ? fixedCard(sit, entry.cat) : null; }
    return entry.id ? BYID[entry.id] || null : null;
  }
  // 抽一手牌：鎖定的卡留著；only 是這次只重抽哪一格（'*keep' = 現有的卡全部留著，只補空格）
  function deal(only){
    const m = mode(), ctx = {mode:m, forbid:forbidden()};
    const old = S.hand && S.hand.slots ? S.hand : {cards:{}};
    const slots = slotsFor(S.level, m);
    const cards = {};
    const kept = cat => { const e = old.cards[cat]; return e && (only ? cat !== only : e.locked) && resolveCard(e) ? e : null; };
    // 先放留著的卡
    slots.forEach(cat => { const e = kept(cat); if (e) cards[cat] = Object.assign({}, e); });
    // 先指定的卡：直接放上去並鎖定
    slots.forEach(cat => { const id = S.pins[cat]; if (id && BYID[id] && cat !== only) cards[cat] = {id, locked: true, picked: true, open: true}; });
    // 情境卡換掉了，原本由它提供的固定卡也要一起拿掉
    const sitEntry = cards.situation;
    Object.keys(cards).forEach(cat => { const e = cards[cat]; if (e.fixed && (!sitEntry || sitEntry.id !== e.fixed)) delete cards[cat]; });
    const chosen = () => Object.values(cards).map(resolveCard).filter(Boolean);

    const order = DRAW_ORDER.filter(k => slots.includes(k)).concat(slots.filter(k => catOf(k) === 'origin'));
    for (const cat of order){
      if (cards[cat]) continue;
      if (cat === 'situation'){
        const lockedCats = Object.keys(cards).filter(k => cards[k].locked);
        // 隱藏卡：只在情境卡要重抽時才有機會出現
        if (!only || only === 'situation'){
          if (SECRETS.length && Math.random() < SECRET_RATE){
            const s = choose(SECRETS.filter(x => fits(x, [], ctx)), 'secret');
            if (s){ cards.situation = {id:s.id, secret:true}; continue; }
          }
        }
        const cands = poolFor('situation').filter(c => {
          if (c.fix && lockedCats.some(k => c.fix[k])) return false;   // 跟鎖定的卡搶同一格
          return fits(c, chosen(), ctx);
        });
        const c = choose(cands, cat);
        cards.situation = c ? {id:c.id} : {id:null};
        if (c && c.fix) Object.keys(c.fix).forEach(k => { if (slots.includes(k) && !cards[k]) cards[k] = {cat:k, fixed:c.id}; });
        continue;
      }
      const kind = catOf(cat);
      let cands = poolFor(kind).filter(x => fits(x, chosen(), ctx));
      if (kind === 'origin'){   // 每位角色盡量抽不同的種族
        const used = Object.keys(cards).filter(k => catOf(k) === 'origin').map(k => cards[k].id);
        const diff = cands.filter(x => !used.includes(x.id)); if (diff.length) cands = diff;
      }
      const c = choose(cands, kind);
      cards[cat] = c ? {id:c.id} : {id:null};
    }
    // 沿用舊牌的翻面狀態
    Object.keys(cards).forEach(cat => { const e = cards[cat], o = old.cards[cat]; e.open = !!(o && o.open && kept(cat)) || !!e.picked; if (e.locked == null) e.locked = false; });
    S.hand = {slots, cards};
    return Object.keys(cards).filter(cat => !(old.cards[cat] && kept(cat)));
  }

  /* ---------- 指令 ---------- */
  // 卡片裡的 A、B…（角色代號）換成人物檔案的名字。
  // 英文指令只換中文卡面也用到的代號，避免把冠詞 "A dragon" 誤換成名字
  function nameSwap(text, zhSource){
    const names = S.people.map((p, i) => (p.name || '').trim() || LETTERS[i]);
    const roles = zhSource == null ? null : new Set((zhSource.match(/(?:^|[^A-Za-z0-9])[A-F](?![A-Za-z0-9])/g) || []).map(m => m.slice(-1)));
    return text.replace(/(^|[^A-Za-z0-9])([A-F])(?![A-Za-z0-9])/g, (all, pre, L) => {
      const i = LETTERS.indexOf(L);
      if (i >= names.length || (roles && !roles.has(L))) return all;
      return pre + names[i];
    });
  }
  function personLine(p, i, en){
    const L = LETTERS[i], bits = [];
    const name = (p.name || '').trim();
    if (p.height) bits.push(en ? p.height + ' cm tall' : p.height + ' 公分');
    if ((p.look || '').trim()) bits.push(p.look.trim().replace(/[。.\s]+$/, ''));
    const head = name ? (en ? name + ' (' + L + ')' : L + '｜' + name) : L;
    let line = '・' + head + (bits.length ? (en ? ': ' : '：') + bits.join(en ? '; ' : '，') : '') + (en ? '.' : '。');
    if (p.forbid && p.forbid.length) line += en ? ' Avoid: ' + p.forbid.join(', ') + '.' : '禁止：' + p.forbid.join('、') + '。';
    return line;
  }
  function heightDiff(){
    const h = S.people.map(p => parseFloat(p.height)).filter(n => n > 0);
    if (S.people.length !== 2 || h.length !== 2) return null;
    return Math.abs(h[0] - h[1]);
  }
  function buildPrompt(){
    const en = S.lang === 'en';
    const H = S.hand; if (!H) return '';
    const L = [];
    L.push(en ? 'If character reference images are provided, keep each character\'s facial features, hairstyle, body type and identifying traits.'
              : '若有提供人物參考圖，請保留人物五官、髮型、身材與辨識特徵。');
    const people = S.people.filter(p => (p.name||'').trim() || p.height || (p.look||'').trim() || (p.forbid||[]).length);
    L.push(en ? 'Characters (' + S.people.length + '):' : '人物（' + S.people.length + ' 人）：');
    if (people.length) S.people.forEach((p, i) => L.push(personLine(p, i, en)));
    else L.push(en ? '・' + S.people.length + ' adult character(s).' : '・' + S.people.length + ' 名成年角色。');
    const d = heightDiff();
    if (d) L.push(en ? 'Height difference: ' + d + ' cm; keep the proportions accurate.' : '身高差 ' + d + ' 公分，請維持正確比例。');
    L.push('');
    H.slots.forEach(cat => {
      const e = H.cards[cat], c = resolveCard(e);
      if (!c) return;   // 沒有合適的卡就整行略過，絕對不輸出 undefined
      const txt = en ? nameSwap(c.promptEn || c.textEn || c.prompt || c.text, (c.prompt || '') + ' ' + (c.text || '')) : nameSwap(c.prompt || c.text);
      if (!txt) return;
      if (e.secret){ L.push(en ? 'Secret card "' + (c.nameEn || c.name) + '": ' + txt : '隱藏卡〈' + c.name + '〉：' + txt); return; }
      if (catOf(cat) === 'origin'){
        const i = +cat.slice(6), p = S.people[i] || {}, who = (p.name || '').trim() || LETTERS[i];
        const nm = en ? (c.textEn || c.text) : c.text, ds = en ? (c.promptEn || c.prompt) : c.prompt;
        L.push(en ? 'Species AU for ' + who + ': ' + nm + (ds ? ' — ' + ds : '') : '種族 AU｜' + who + '：' + nm + (ds ? '，' + ds : ''));
        return;
      }
      if (cat === 'situation' && c.name) { L.push(en ? 'Scenario "' + (c.nameEn || c.name) + '": ' + txt : '情境〈' + c.name + '〉：' + txt); return; }
      L.push((en ? EN_LABEL[cat] + ': ' : CAT[cat].zh + '：') + txt);
    });
    L.push('');
    L.push(en ? 'Aspect ratio ' + S.ratio + '. Natural human proportions; follow the specified pose and composition closely.'
              : '畫面比例：' + S.ratio + '。自然人體比例，嚴格遵循指定姿勢與構圖。');
    // 固定禁止事項：每次都附上，避免常見的生圖崩壞
    L.push(en ? 'Avoid: extra or missing limbs, extra or fused fingers, deformed hands, distorted faces or bodies, extra people beyond the ' + S.people.length + ' listed, duplicated characters, text, watermarks or signatures.'
              : '禁止：多餘或缺少的肢體、多指或手指黏連、手部變形、臉部或身體扭曲、多出設定以外的人物、同一角色重複出現、文字、浮水印或簽名。');
    return L.join('\n');
  }
  function renderPrompt(){
    const box = $('#fs-prompt'), btn = $('#fs-copy');
    const H = S.hand;
    const ready = H && H.slots.every(cat => !H.cards[cat] || H.cards[cat].open);
    if (!H){ box.textContent = '翻開所有卡片後，完整指令會出現在這裡。'; box.classList.add('wait'); btn.disabled = true; return; }
    if (!ready){ box.textContent = '還有卡片沒翻開。點卡背翻牌，或按「全部揭曉」。'; box.classList.add('wait'); btn.disabled = true; return; }
    box.textContent = buildPrompt(); box.classList.remove('wait'); btn.disabled = false;
  }

  /* ---------- 畫面：人物檔案 ---------- */
  function renderMode(){
    const m = mode(), d = heightDiff();
    $('#fs-mode').innerHTML = '目前模式 <b>' + MODE[m][0] + ' ' + MODE[m][1] + '</b><span>' + S.people.length + ' 人</span>';
    $('#fs-diff').textContent = d != null ? '身高差 ' + d + ' cm' : '';
    $('#fs-add').disabled = S.people.length >= MAX_PEOPLE;
  }
  function renderCast(){
    const groups = FORBID_GROUPS.filter(g => META.tags[g]);
    $('#fs-cast').innerHTML = S.people.map((p, i) => {
      const n = (p.forbid || []).length;
      return '<div class="fs-person" data-i="' + i + '">' +
        '<div class="who"><span class="tag">' + LETTERS[i] + '</span><b>角色 ' + LETTERS[i] + '</b>' +
        (S.people.length > 1 ? '<button class="del" type="button" data-del>移除</button>' : '') + '</div>' +
        '<div class="row2"><div><label for="fs-n' + i + '">姓名</label><input id="fs-n' + i + '" data-f="name" maxlength="40" value="' + esc(p.name) + '" placeholder="例：角色的名字"></div>' +
        '<div><label for="fs-h' + i + '">身高 cm</label><input id="fs-h' + i + '" data-f="height" inputmode="numeric" maxlength="5" value="' + esc(p.height) + '" placeholder="' + (i ? '160' : '175') + '"></div></div>' +
        '<label for="fs-l' + i + '">固定外貌與人物限制</label><textarea id="fs-l' + i + '" data-f="look" maxlength="400" placeholder="例：成年，黑色長髮，灰色眼睛，左耳一枚銀耳環，不露齒笑。">' + esc(p.look) + '</textarea>' +
        '<details' + (n ? ' open' : '') + '><summary>禁止事項<small>' + (n ? '已勾 ' + n + ' 項' : '抽卡時會避開') + '</small></summary><div class="fs-forbid">' +
        groups.map(g => '<h4>' + esc(g) + '</h4><div class="fs-chips">' + META.tags[g].map(t => '<button type="button" data-forbid="' + esc(t) + '" aria-pressed="' + ((p.forbid||[]).includes(t) ? 'true' : 'false') + '">' + esc(t) + '</button>').join('') + '</div>').join('') +
        '</div></details></div>';
    }).join('');
    renderMode();
  }
  function castText(){ return S.people.map((p, i) => personLine(p, i, false)).join('\n') + (heightDiff() ? '\n身高差 ' + heightDiff() + ' 公分。' : ''); }

  /* ---------- 畫面：牌組 ---------- */
  function renderDecks(){
    const live = META.decks.filter(d => deckLive(d) && !d.addon);
    $('#fs-decks').innerHTML = live.map(d => {
      const ok = deckReady(d);
      return '<button class="fs-deck" type="button" role="radio" data-deck="' + esc(d.code) + '" style="--deck:' + esc(d.color || '#EBCBD3') + '" aria-checked="' + (d.code === S.deck) + '"' + (ok ? '' : ' disabled') + '>' +
        (ok ? '' : '<i class="soon">製作中</i>') + '<small>' + esc(d.en || d.code) + '</small><b>' + esc(d.name) + '</b><span>' + esc(d.line) + '</span></button>';
    }).join('');
    document.querySelectorAll('[data-level]').forEach(b => b.setAttribute('aria-checked', b.dataset.level === S.level));
    document.querySelectorAll('[data-quick]').forEach(b => b.setAttribute('aria-checked', (b.dataset.quick === '1') === S.quick));
    document.querySelectorAll('[data-lang]').forEach(b => b.setAttribute('aria-checked', b.dataset.lang === S.lang));
    const ad = addonDecks()[0], box = $('#fs-origin');
    box.hidden = !ad;
    if (ad){ box.querySelector('b').textContent = ad.name; box.querySelector('span').textContent = ad.line; document.querySelectorAll('[data-origin]').forEach(b => b.setAttribute('aria-checked', (b.dataset.origin === '1') === S.origin)); }
    $('#fs-ratio').value = S.ratio;
  }

  /* ---------- 畫面：牌桌 ---------- */
  const DOOR = '<svg viewBox="70 30 420 765" aria-hidden="true"><polygon points="262,320 335,282 335,730 262,705" fill="#FFFDF9" fill-opacity=".45"/><polygon points="335,276 472,200 472,780 335,730" fill="#FFFDF9" fill-opacity=".9"/><polygon points="85,175 335,45 335,282 262,320 262,705 85,770" fill="#FFFDF9" fill-opacity=".7"/></svg>';
  function cardHTML(cat, e, i){
    const c = resolveCard(e);
    const d = deckOf(S.deck) || {};
    const own = c && c.deck ? deckOf(c.deck) : null;
    const color = e.secret ? '#2E2028' : (own && own.color) || d.color || '#EBCBD3';
    const cls = ['fs-card', cat === 'situation' ? 'sit' : '', catOf(cat) === 'origin' ? 'origin' : '', e.locked ? 'locked' : '', e.fixed ? 'fixed' : '', e.secret ? 'secret' : '', c ? '' : 'none', e.open ? 'revealed' : 'back'].filter(Boolean).join(' ');
    const kind = catOf(cat), pi = kind === 'origin' ? +cat.slice(6) : -1;
    const who = pi >= 0 ? ((S.people[pi] || {}).name || '').trim() || '角色 ' + LETTERS[pi] : '';
    const label = e.secret ? ['SECRET — ' + c.id.replace(/\D+/g, ''), '隱藏卡'] : pi >= 0 ? ['ORIGIN · ' + LETTERS[pi], '種族 AU｜' + who] : [CAT[kind].en, CAT[kind].zh];
    let body;
    if (!c) body = '<p class="txt">這套牌組暫時沒有適合這一幕的' + CAT[kind].zh + '卡，指令會先略過這一行。</p>';
    else if (pi >= 0) body = '<p class="name">' + esc(c.text) + '</p><p class="txt">' + esc(c.prompt || '') + '</p>';
    else if (c.name) body = '<p class="name">' + esc(c.name) + '</p><p class="txt">' + esc(nameSwap(c.text)) + '</p>';
    else body = '<p class="txt">' + esc(nameSwap(c.text)) + '</p>';
    const acts = e.fixed ? '<p class="given">由情境〈' + esc((BYID[e.fixed] || {}).name || '') + '〉提供</p>'
      : '<div class="acts"><button type="button" data-redraw="' + cat + '"' + (e.locked ? ' disabled' : '') + '>↻ 重抽</button>' +
        (c ? '<button type="button" data-lock="' + cat + '" aria-pressed="' + !!e.locked + '">' + (e.locked ? '已鎖定' : '鎖定') + '</button>' : '') + '</div>';
    const idTag = c && !c.fixedBy && !e.secret ? '<i>' + esc(c.id) + '</i>' : '';
    return '<article class="' + cls + '" data-cat="' + cat + '" style="--deck:' + esc(color) + ';animation-delay:' + (i * 90) + 'ms">' +
      '<div class="fs-face" aria-hidden="' + !e.open + '"><div class="cat"><span>' + esc(label[0]) + '</span>' + idTag + '</div><div class="zh">' + esc(label[1]) + '</div>' + body + acts + '</div>' +
      '<button class="fs-back" type="button" data-flip="' + cat + '" aria-label="翻開' + CAT[kind].zh + '卡"' + (e.open ? ' tabindex="-1" aria-hidden="true"' : '') + '>' +
      '<span class="top">FRAME / SHUFFLE</span>' + DOOR + '<span class="code">' + esc(e.secret ? '？？？' : (d.en || 'FRAME')) + '</span></button></article>';
  }
  // 可以自己指定的格子：關係、每位角色的種族
  const PICKABLE = slot => slot === 'relation' || catOf(slot) === 'origin';
  function pickOptions(kind){
    const forbid = forbidden(), m = mode(), seen = new Set();
    return poolFor(kind).filter(o => (!o.modes.length || o.modes.includes(m)) && !o.tags.some(t => forbid.has(t)))
      .filter(o => { const k = nameSwap(o.text); if (seen.has(k)) return false; seen.add(k); return true; });
  }
  function pickSelect(slot, value){
    return '<select data-pin="' + slot + '"><option value="">隨機抽</option>' +
      pickOptions(catOf(slot)).map(o => '<option value="' + esc(o.id) + '"' + (o.id === value ? ' selected' : '') + '>' + esc(nameSwap(o.text)) + '</option>').join('') + '</select>';
  }
  // 牌桌上方「先指定」：抽之前就能選好關係和種族
  function renderPins(){
    const box = $('#fs-pins'); if (!box) return;
    if (!S.deck || !META || !deckFiles(S.deck).every(f => loaded.has(f))) return;   // 牌組還沒載完，等一下再畫
    const slots = slotsFor(S.level, mode()).filter(PICKABLE);
    const ready = slots.filter(slot => poolFor(catOf(slot)).length);
    let gone = false;
    Object.keys(S.pins).forEach(k => { if (!ready.includes(k) || !pickOptions(catOf(k)).some(o => o.id === S.pins[k])){ delete S.pins[k]; gone = true; } });
    if (gone) save();
    box.hidden = !ready.length;
    box.innerHTML = ready.length ? '<span class="fs-pins-t">先指定<small>選填</small></span>' + ready.map(slot => {
      const i = catOf(slot) === 'origin' ? +slot.slice(6) : -1;
      const lab = i >= 0 ? '種族｜' + (((S.people[i] || {}).name || '').trim() || '角色 ' + LETTERS[i]) : '關係';
      return '<label>' + esc(lab) + pickSelect(slot, S.pins[slot] || '') + '</label>';
    }).join('') : '';
  }
  function setPick(slot, id){
    if (id) S.pins[slot] = id; else delete S.pins[slot];
    if (!S.hand || !S.hand.slots.includes(slot)){ save(); renderPins(); return; }
    if (id){ S.hand.cards[slot] = {id, locked: true, open: true, picked: true}; save(); renderTable(); }
    else { const cur = S.hand.cards[slot] || {}, k = catOf(slot); if (cur.id) recent[k] = [cur.id].concat((recent[k] || []).filter(x => x !== cur.id)); cur.locked = false; cur.picked = false; draw(slot); }
  }
  function renderTable(dealt){
    const t = $('#fs-table'), H = S.hand;
    renderPins();
    if (!H){
      t.classList.add('empty');
      t.innerHTML = '<div class="fs-empty"><b>THE NEXT FRAME IS WAITING.</b>選好人物和牌組，按「抽取我的下一幕」。</div>';
      $('#fs-reveal').hidden = true; renderPrompt(); return;
    }
    t.classList.remove('empty');
    t.innerHTML = H.slots.map((cat, i) => cardHTML(cat, H.cards[cat] || {id:null, open:true}, i)).join('');
    if (dealt) dealt.forEach(cat => { const el = t.querySelector('[data-cat="' + cat + '"]'); if (el && el.classList.contains('back')) el.classList.add('deal'); });
    $('#fs-reveal').hidden = H.slots.every(cat => !H.cards[cat] || H.cards[cat].open);
    renderPrompt();
  }
  function flip(cat){
    const e = S.hand && S.hand.cards[cat]; if (!e || e.open) return;
    e.open = true; save();
    const el = $('#fs-table [data-cat="' + cat + '"]');
    if (el){ el.classList.remove('back','deal'); el.classList.add('revealed'); el.querySelector('.fs-face').setAttribute('aria-hidden','false'); const b = el.querySelector('.fs-back'); b.tabIndex = -1; b.setAttribute('aria-hidden','true'); }
    if (S.hand.slots.every(c => !S.hand.cards[c] || S.hand.cards[c].open)){ $('#fs-reveal').hidden = true; renderPrompt(); }
    else renderPrompt();
  }
  function revealAll(){
    const closed = S.hand.slots.filter(c => S.hand.cards[c] && !S.hand.cards[c].open);
    if (S.quick || reduce.matches) closed.forEach(flip);
    else closed.forEach((c, i) => setTimeout(() => flip(c), i * 140));
  }
  async function draw(only){
    if (!S.deck){ toast('先選一套牌組'); return; }
    await ensureDeck(S.deck);
    const dealt = deal(only);
    const open = S.quick || reduce.matches || !!only;   // 單張重抽直接翻開
    dealt.forEach(cat => { const e = S.hand.cards[cat]; if (e) e.open = open || !!e.picked; });
    save(); renderTable(open ? null : dealt);
    if (S.hand.cards.situation && S.hand.cards.situation.secret && S.hand.cards.situation.open) toast('你抽到了一張隱藏卡 ✦');
  }

  /* ---------- 事件 ---------- */
  function bind(){
    const cast = $('#fs-cast');
    cast.addEventListener('input', e => {
      const box = e.target.closest('.fs-person'); const f = e.target.dataset.f; if (!box || !f) return;
      let v = e.target.value; if (f === 'height'){ v = v.replace(/[^\d.]/g, ''); if (v !== e.target.value) e.target.value = v; }
      S.people[+box.dataset.i][f] = v; save(); renderMode(); if (S.hand) renderPrompt();
      if (f === 'name'){ if (S.hand) renderTable(); else renderPins(); }
    });
    cast.addEventListener('click', e => {
      const box = e.target.closest('.fs-person'); if (!box) return;
      const i = +box.dataset.i;
      if (e.target.closest('[data-del]')){ S.people.splice(i, 1); afterCastChange(); return; }
      const chip = e.target.closest('[data-forbid]');
      if (chip){
        const t = chip.dataset.forbid, list = S.people[i].forbid || (S.people[i].forbid = []);
        const k = list.indexOf(t); if (k < 0) list.push(t); else list.splice(k, 1);
        chip.setAttribute('aria-pressed', k < 0); box.querySelector('summary small').textContent = list.length ? '已勾 ' + list.length + ' 項' : '抽卡時會避開';
        save(); renderPins(); if (S.hand) renderPrompt();
      }
    });
    $('#fs-add').addEventListener('click', () => { if (S.people.length < MAX_PEOPLE){ S.people.push({name:'',height:'',look:'',forbid:[]}); afterCastChange(); const last = cast.querySelector('.fs-person:last-child input'); if (last) last.focus(); } });
    $('#fs-copy-cast').addEventListener('click', () => copyText(castText(), '人物設定已複製 ♡'));
    $('#fs-decks').addEventListener('click', e => {
      const b = e.target.closest('[data-deck]'); if (!b || b.disabled) return;
      if (S.deck === b.dataset.deck) return;
      S.deck = b.dataset.deck; S.hand = null; save(); renderDecks(); renderTable();
      ensureDeck(S.deck).then(renderPins, () => toast('牌組載入失敗，請重新整理'));
    });
    document.querySelectorAll('[data-level]').forEach(b => b.addEventListener('click', () => { if (S.level === b.dataset.level) return; S.level = b.dataset.level; S.hand = null; save(); renderDecks(); renderTable(); }));
    document.querySelectorAll('[data-quick]').forEach(b => b.addEventListener('click', () => { S.quick = b.dataset.quick === '1'; save(); renderDecks(); }));
    document.querySelectorAll('[data-origin]').forEach(b => b.addEventListener('click', async () => {
      const on = b.dataset.origin === '1'; if (S.origin === on) return;
      S.origin = on; save(); renderDecks();
      if (S.deck) await ensureDeck(S.deck).catch(() => {});
      if (S.hand) draw('*keep');   // 只補上或拿掉種族卡，其他卡都不動
      else renderPins();
    }));
    document.querySelectorAll('[data-lang]').forEach(b => b.addEventListener('click', () => { S.lang = b.dataset.lang; save(); renderDecks(); renderPrompt(); }));
    $('#fs-ratio').addEventListener('change', e => { S.ratio = e.target.value; save(); renderPrompt(); });
    $('#fs-draw').addEventListener('click', () => draw().catch(e => { console.error(e); toast('牌組載入失敗，請重新整理'); }));
    $('#fs-reveal').addEventListener('click', revealAll);
    $('#fs-copy').addEventListener('click', () => copyText($('#fs-prompt').textContent, '指令已複製，去生圖吧 ✦'));
    $('#fs-pins').addEventListener('change', e => { const sel = e.target.closest('[data-pin]'); if (sel) setPick(sel.dataset.pin, sel.value); });
    $('#fs-table').addEventListener('click', e => {
      const f = e.target.closest('[data-flip]'); if (f){ flip(f.dataset.flip); return; }
      const r = e.target.closest('[data-redraw]'); if (r){ draw(r.dataset.redraw); return; }
      const l = e.target.closest('[data-lock]');
      if (l){ const e2 = S.hand.cards[l.dataset.lock]; e2.locked = !e2.locked; if (!e2.locked){ e2.picked = false; delete S.pins[l.dataset.lock]; } save(); renderTable(); const again = $('#fs-table [data-lock="' + l.dataset.lock + '"]'); if (again) again.focus(); }
    });
  }
  // 人數變了，模式就變了：牌面重來（鎖定的卡如果不適合新模式，抽的時候會被換掉）
  function afterCastChange(){
    save(); renderCast(); renderPins();
    if (S.hand){
      const want = slotsFor(S.level, mode());
      if (want.filter(k => catOf(k) !== 'origin').join() !== S.hand.slots.filter(k => catOf(k) !== 'origin').join()) { S.hand = null; save(); renderTable(); }
      else if (want.join() !== S.hand.slots.join()) draw('*keep');
      else renderTable();
    }
  }

  /* ---------- 開始 ---------- */
  (async function start(){
    load();
    try{
      META = await getJSON('meta.json');
      SECRETS = (await getJSON('hidden.json')).map(s => Object.assign({modes:[], tags:[]}, s, {secret:true, all:[], any:[], ex:[]}));
    }catch(e){ $('#fs-table').innerHTML = '<div class="fs-empty"><b>牌組載入失敗</b>請重新整理頁面再試一次。</div>'; return; }
    const usable = META.decks.filter(d => deckLive(d) && deckReady(d));
    if (!usable.some(d => d.code === S.deck)) { S.deck = usable.length ? usable[0].code : ''; S.hand = null; }
    if (!['simple','advanced'].includes(S.level)) S.level = 'simple';
    if (!['zh','en'].includes(S.lang)) S.lang = 'zh';
    renderCast(); renderDecks(); bind();
    if (S.deck) await ensureDeck(S.deck).catch(() => {});
    // 上次的牌面：卡片還在才沿用，不然重來
    if (S.hand && !(S.hand.slots.join() === slotsFor(S.level, mode()).join() && S.hand.slots.every(cat => !S.hand.cards[cat] || S.hand.cards[cat].id === null || resolveCard(S.hand.cards[cat])))) S.hand = null;
    renderTable();
  })();
})();
