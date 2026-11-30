/* 지역·글 찾기(2026-12-01 참고 사이트 검토) — 모든 탭바 페이지가 이 파일 하나를 싣는다(정본 tools/site_nav.find_tag, 주소의 v 는 이
   파일 내용의 해시). 왜: 시도 16곳·시군구 180여 곳·글 100여 편이 있는데 이름으로 찾는 길이 없어, '시흥'이 궁금한 사람은 지도에서 경기를
   골라 내려가야 했다.
   - 단추: 1023px 이하는 화면 오른쪽 위 아이콘(첫 화면 높이를 쓰지 않는다 — 글 흐름 밖), 1024px 이상은 위 내비 오른쪽.
     허브(지역·콘텐츠)의 [data-find] 상자도 같은 창을 연다. '/' 키로도 연다.
   - 색인: /reports/find.json(make_content_pages.find_index 가 매 회차 굽는다). 창을 처음 열 때 한 번 받는다.
   - 결과: 시도 공급 리포트 · 시군구 시세 · 글. 낱말을 띄어 쓰면 모두 든 것만, 초성('ㅅㅎ')도 찾는다.
   - 아무것도 보내지 않는다(GA 이벤트 없음, 찾은 말을 어디에도 저장하지 않는다). */
(function(){
  if(window.__agongFind) return;
  window.__agongFind=1;
  var d=document, IDX=null, WAIT=null, box=null, inp=null, out=null;
  var MAG='<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><circle cx="11" cy="11" r="6.5" fill="none" stroke="currentColor" stroke-width="2"/><path d="M16 16l5 5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>';
  var CSS='.fd-btn{position:absolute;top:8px;right:8px;z-index:6;display:inline-flex;align-items:center;justify-content:center;width:44px;height:44px;padding:0;border:0;border-radius:3px;background:none;color:#131e24;font:inherit;font-size:14px;cursor:pointer}'
    +'.fd-btn span,.fd-btn kbd{display:none}.fd-btn:hover{background:rgba(19,30,36,.06)}.fd-btn:focus-visible{outline:2px solid #131e24;outline-offset:-2px}'
    +'@media(min-width:1024px){.fd-btn{position:fixed;top:6px;right:max(24px,calc(50% - 630px));z-index:101;width:210px;height:40px;justify-content:flex-start;gap:8px;padding:0 10px;color:#fff;background:rgba(255,255,255,.1);border:1px solid rgba(255,255,255,.3)}'
    +'.fd-btn:hover{background:rgba(255,255,255,.18)}.fd-btn:focus-visible{outline-color:#fff}.fd-btn span{display:block}.fd-btn kbd{display:block;margin-left:auto;padding:1px 7px;border:1px solid rgba(255,255,255,.4);border-radius:3px;font:inherit;font-size:13px}}'
    +'@media print{.fd-btn{display:none}}'
    +'.fd{box-sizing:border-box;width:min(600px,calc(100vw - 16px));max-width:none;max-height:min(640px,calc(100vh - 16px));max-height:min(640px,calc(100dvh - 16px));margin:8px auto auto;padding:0;border:1px solid #131e24;border-radius:3px;background:#fff;color:#131e24;overflow:hidden;font-size:15px;line-height:1.45}'
    +'.fd[open]{display:flex;flex-direction:column}@media(min-width:1024px){.fd{margin-top:64px}}'
    +'.fd::backdrop{background:rgba(19,30,36,.45)}'
    +'.fd-h{display:flex;align-items:center;gap:6px;flex:none;padding:6px 6px 6px 14px;border-bottom:1px solid #c4cec9}.fd-h:focus-within{border-bottom-color:#16325c;box-shadow:inset 0 -1px 0 #16325c}'
    +'.fd-h svg{flex:none;color:#5e6f74}.fd-h input{flex:1 1 0;min-width:0;height:44px;padding:0 4px;border:0;background:none;color:inherit;font:inherit;font-size:17px}.fd .fd-h input:focus,.fd .fd-h input:focus-visible{outline:none;box-shadow:none}.fd-h input::-webkit-search-cancel-button{display:none}'
    +'.fd-x{flex:none;height:44px;min-width:56px;padding:0 10px;border:0;border-radius:3px;background:none;color:#4c5f66;font:inherit;font-size:14px;cursor:pointer}.fd-x:hover{background:#e9edeb}.fd-x:focus-visible{outline:2px solid #131e24;outline-offset:-2px}'
    +'.fd-o{flex:1 1 auto;min-height:0;overflow-y:auto;overscroll-behavior:contain;padding:4px 0 10px}'
    +'.fd-t{margin:10px 14px 2px;font-size:13px;font-weight:600;color:#5e6f74}'
    +'.fd-r{display:flex;align-items:baseline;gap:10px;min-height:44px;box-sizing:border-box;padding:10px 14px;color:#131e24;text-decoration:none}'
    +'.fd-r:hover,.fd-r:focus{background:#e8eef7;outline:none}.fd-r:focus-visible{outline:2px solid #16325c;outline-offset:-2px}'
    +'.fd-n{flex:1 1 auto;min-width:0;font-weight:600}.fd-n mark{background:#ffe066;color:inherit}.fd-s{flex:none;font-size:13px;color:#4c5f66;font-variant-numeric:tabular-nums;white-space:nowrap}'
    +'.fd-s.u{color:#a93226}.fd-s.d{color:#1a5276}'
    +'.fd-c{display:flex;flex-wrap:wrap;gap:8px;margin:6px 14px 4px}.fd-c a{display:inline-flex;align-items:center;min-height:40px;padding:0 13px;border:1px solid #c4cec9;border-radius:3px;background:#fff;color:#131e24;font-size:14px;text-decoration:none}'
    +'.fd-c a:hover{border-color:#131e24}.fd-c a:focus-visible{outline:2px solid #16325c;outline-offset:1px}'
    +'.fd-e{margin:16px 14px;font-size:14px;color:#4c5f66}';

  function mk(tag,cls,txt){ var e=d.createElement(tag); if(cls) e.className=cls; if(txt!=null) e.textContent=txt; return e; }
  function norm(s){ return String(s).toLowerCase().replace(/[\s·]/g,''); }
  var CHO='ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ';
  function cho(s){ return norm(s).replace(/[가-힣]/g,function(c){ return CHO[Math.floor((c.charCodeAt(0)-44032)/588)]; }); }
  /* 낱말 하나가 글자에 맞는 정도: 앞에서 맞으면 2, 안에서 맞으면 1, 아니면 0. 초성만 쓴 낱말은 초성끼리 견준다. */
  function fit(text,w){ var i=(/^[ㄱ-ㅎ]+$/.test(w)?cho(text):norm(text)).indexOf(norm(w)); return i<0?0:(i===0?2:1); }
  function score(text,ws){ var s=0; for(var k=0;k<ws.length;k++){ var f=fit(text,ws[k]); if(!f) return 0; s+=f; } return s; }
  function pick(list,ws,textOf,max){
    return list.map(function(x,i){ return [score(textOf(x),ws),i,x]; }).filter(function(a){ return a[0]>0; })
      .sort(function(a,b){ return b[0]-a[0]||a[1]-b[1]; }).slice(0,max).map(function(a){ return a[2]; });
  }
  /* 맞은 글자만 형광으로(띄어 쓴 낱말은 처음 맞은 것 하나). 이름은 글자로만 넣는다 — 색인의 글자를 HTML 로 읽지 않는다. */
  function name(txt,ws){
    var e=mk('span','fd-n'), low=txt.toLowerCase(), at=-1, len=0;
    (ws||[]).some(function(w){ at=low.indexOf(w.toLowerCase()); len=w.length; return at>=0; });
    if(at<0){ e.textContent=txt; return e; }
    e.appendChild(d.createTextNode(txt.slice(0,at)));
    e.appendChild(mk('mark','',txt.slice(at,at+len)));
    e.appendChild(d.createTextNode(txt.slice(at+len)));
    return e;
  }
  function row(href,txt,sub,ws,cls){
    var a=mk('a','fd-r'); a.href=href;
    a.appendChild(name(txt,ws));
    if(sub) a.appendChild(mk('span','fd-s'+(cls?' '+cls:''),sub));
    return a;
  }
  function group(t,rows){ if(!rows.length) return; out.appendChild(mk('h3','fd-t',t)); rows.forEach(function(r){ out.appendChild(r); }); }
  function draw(){
    if(!IDX||!out) return;
    var q=inp.value.trim(), ws=q?q.split(/\s+/):[];
    out.textContent='';
    out.scrollTop=0;
    if(!ws.length){
      out.appendChild(mk('h3','fd-t','시도 공급 리포트'));
      var c=mk('div','fd-c');
      IDX.z.forEach(function(z){ var a=mk('a','',z[0]); a.href=z[1]; c.appendChild(a); });
      out.appendChild(c);
      return;
    }
    var z=pick(IDX.z,ws,function(x){ return x[0]; },4), s=pick(IDX.s,ws,function(x){ return x[0]+' '+x[2]; },8),
        p=pick(IDX.p,ws,function(x){ return x[0]+' '+x[4]; },10);
    /* 시군구만 맞았으면 그 시군구가 든 시도의 공급 리포트도 함께 — 공급 판정은 시도 단위라 '시흥'의 답은 경기에 있다 */
    if(!z.length&&s.length) z=IDX.z.filter(function(x){ return x[0]===s[0][2]; });
    group('시도 공급 리포트',z.map(function(x){ return row(x[1],x[0]+' 아파트 공급',x[2],ws); }));
    group('시군구 시세'+(IDX.w?' · '+IDX.w+' 조사 매매':''),s.map(function(x){
      return row('/#stats-market-week~'+x[1],x[0],x[3],ws,/^\+(?!0\.00)/.test(x[3])?'u':/^[−-]/.test(x[3])?'d':''); }));
    group('글',p.map(function(x){ return row(x[1],x[0],x[2],ws); }));
    if(!out.firstChild) out.appendChild(mk('p','fd-e','‘'+q+'’에 맞는 지역이나 글이 없습니다.'));
  }
  function load(){
    if(IDX) return;
    WAIT=WAIT||fetch('/reports/find.json').then(function(r){ if(!r.ok) throw new Error(r.status); return r.json(); });
    WAIT.then(function(j){ IDX=j; draw(); }).catch(function(){
      WAIT=null;
      if(out){ out.textContent=''; out.appendChild(mk('p','fd-e','목록을 불러오지 못했습니다. 잠시 뒤 다시 열어 주세요.')); }
    });
  }
  function build(){
    box=mk('dialog','fd');
    box.setAttribute('aria-label','지역·글 찾기');
    var h=mk('div','fd-h'); h.innerHTML=MAG;
    inp=mk('input'); inp.type='search'; inp.setAttribute('aria-label','지역이나 글 이름'); inp.placeholder='예: 시흥, 분당, 재건축';
    inp.autocomplete='off'; inp.spellcheck=false; inp.setAttribute('enterkeyhint','go');
    var x=mk('button','fd-x','닫기'); x.type='button'; x.addEventListener('click',shut);
    h.appendChild(inp); h.appendChild(x);
    out=mk('div','fd-o');
    box.appendChild(h); box.appendChild(out);
    d.body.appendChild(box);
    inp.addEventListener('input',draw);
    box.addEventListener('click',function(e){
      if(e.target===box) shut();                                              // 창 밖(배경)을 누르면 닫는다
      else if(e.target.closest&&e.target.closest('a')) setTimeout(shut,0);    // 같은 문서의 해시로 가는 결과는 창이 남으므로 닫는다
    });
    box.addEventListener('keydown',function(e){
      var rs=[].slice.call(out.querySelectorAll('a')), i=rs.indexOf(d.activeElement);
      if(e.key==='ArrowDown'&&rs.length){ e.preventDefault(); rs[Math.min(rs.length-1,i+1)].focus(); }
      else if(e.key==='ArrowUp'&&i>=0){ e.preventDefault(); (i?rs[i-1]:inp).focus(); }
      else if(e.key==='Enter'&&d.activeElement===inp&&!e.isComposing&&inp.value.trim()&&rs[0]){ e.preventDefault(); rs[0].click(); }
    });
  }
  function open(){
    if(!box) build();
    if(box.open) return;
    if(box.showModal) box.showModal(); else box.setAttribute('open','');
    inp.focus(); inp.select();
    load(); draw();
  }
  function shut(){ if(!box||!box.open) return; if(box.close) box.close(); else box.removeAttribute('open'); }
  function start(){
    var st=mk('style','',CSS); d.head.appendChild(st);
    var b=mk('button','fd-btn'); b.type='button';
    b.setAttribute('aria-haspopup','dialog'); b.setAttribute('aria-label','지역·글 찾기');
    b.innerHTML=MAG+'<span>지역·글 찾기</span><kbd aria-hidden="true">/</kbd>';
    b.addEventListener('click',open);
    d.body.insertBefore(b,d.querySelector('.bottomnav')||null);
    d.addEventListener('click',function(e){ if(e.target.closest&&e.target.closest('[data-find]')){ e.preventDefault(); open(); } });
    d.addEventListener('keydown',function(e){
      if(e.key!=='/'||e.ctrlKey||e.metaKey||e.altKey) return;
      var t=e.target, n=t&&t.tagName;
      if(n==='INPUT'||n==='TEXTAREA'||n==='SELECT'||(t&&t.isContentEditable)) return;
      e.preventDefault(); open();
    });
  }
  if(d.body) start(); else d.addEventListener('DOMContentLoaded',start);
})();
