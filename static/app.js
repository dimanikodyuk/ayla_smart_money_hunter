"use strict";
const el=id=>document.getElementById(id), esc=x=>String(x??"—").replace(/[&<>"']/g,m=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[m])),
 num=(x,n=2)=>x==null?"—":Number(x).toLocaleString("uk-UA",{minimumFractionDigits:n,maximumFractionDigits:n}),
 signed=(x,n=2)=>x==null?"—":(x>0?"+":"")+num(x,n), money=x=>"$"+num(x),
 tone=x=>x>0?"positive":x<0?"negative":"neutral", date=x=>x?new Date(x).toLocaleString("uk-UA",{timeZone:"Europe/Kyiv"}):"—",
 addr=x=>x?x.slice(0,8)+"…"+x.slice(-6):"—";
let tab="paper",paper=null,back=null,intel=null,selected="direct",dimension="coin",busy=false,error="";
let paperSelected=null,backSelected="direct",intelSelected="direct",paperPage=1,pageSize=20,tradeCoin="all",tradeDirection="all",tradeResult="all",tradeSort="latest",strategySort="pnl",resetBusy=false,actionMessage="";
const signedMoney=(x,d=2)=>x==null?"—":(x<0?"−":x>0?"+":"")+"$"+num(Math.abs(x),d);
const paperQuery=()=>{const p=new URLSearchParams({page:String(paperPage),page_size:String(pageSize),coin:tradeCoin,direction:tradeDirection,result:tradeResult,sort:tradeSort});if(paperSelected)p.set("strategy",paperSelected);return p.toString()};
function pickPaper(id,jump=false){paperSelected=id;selected=id;paperPage=1;tradeCoin="all";tradeDirection="all";tradeResult="all";render();if(jump)el("strategy-detail")?.scrollIntoView({behavior:"smooth",block:"start"});refresh()}
const option=(value,label,current)=>'<option value="'+esc(value)+'" '+(value===current?"selected":"")+'>'+esc(label)+'</option>';
const directionLabel=x=>x===1?"LONG":"SHORT";
const reasonLabel=x=>({leader_exit:"Вихід лідера",SL:"Stop Loss",TP:"Take Profit",end:"Кінець тесту"})[x]||x;
const pct=x=>num(x)+"%";
const $=s=>document.querySelector(s);
async function fetchJson(path){const r=await fetch(path,{cache:"no-store"});if(!r.ok)throw new Error(path+" ("+r.status+")");return r.json()}
function kpi(label,value,sub="",cls=""){return '<div class="kpi"><h3>'+esc(label)+'</h3><div class="big '+cls+'">'+esc(value)+'</div><div class="sub">'+esc(sub)+'</div></div>'}
function table(head,rows){return '<div class="table-wrap"><table><thead><tr>'+head.map(x=>'<th>'+esc(x)+'</th>').join("")+'</tr></thead><tbody>'+rows.join("")+'</tbody></table></div>'}
function tr(cells){return '<tr>'+cells.map(x=>'<td>'+x+'</td>').join("")+'</tr>'}
function pnl(x,suffix=""){return '<span class="'+tone(x)+'">'+esc(signed(x)+suffix)+'</span>'}
function panel(title,body){return '<section class="panel"><h2>'+esc(title)+'</h2>'+body+'</section>'}
const strategyTable=d=>table(["Стратегія",...(tab==="paper"?["Початок"]:[]),"Баланс","PnL, $","ROI","Угоди","Win rate","Просадка","Комісії","Funding"],d.strategies.map(s=>tr([esc(s.label),...(tab==="paper"?[esc(date(s.started_at))]:[]),esc(money(s.equity)),pnl(s.pnl),pnl(s.roi_pct,"%"),esc(s.trades),esc(s.win_rate==null?"—":num(s.win_rate)+"%"),esc(num(s.max_dd_pct)+"%"),esc(money(s.fees)),pnl(s.funding)])));
function chartPanel(d){return '<section class="panel"><div class="panel-top"><h2>Динаміка equity</h2><select id="strategy" aria-label="Стратегія">'+d.strategies.map(s=>'<option value="'+esc(s.strategy)+'" '+(selected===s.strategy?"selected":"")+'>'+esc(s.label)+'</option>').join("")+'</select></div><canvas id="chart" class="chart" aria-label="Графік equity"></canvas></section>'}
function trades(d){const rows=d.trades[selected]||[];return panel("Угоди — "+(d.strategies.find(s=>s.strategy===selected)?.label||selected),rows.length?table(["Монета","Напрям","Вхід","Вихід","PnL, $","Причина"],rows.slice(0,100).map(t=>tr([esc(t.coin),esc(t.side===1?"LONG":"SHORT"),esc(date(t.start)),esc(date(t.end)),pnl(t.pnl),esc(t.reason)]))):'<p class="muted">Угод ще немає.</p>')}
function draw(d){const canvas=el("chart");if(!canvas)return;const a=d.curves[selected]||[],ctx=canvas.getContext("2d"),w=canvas.clientWidth,h=canvas.clientHeight,pixel=devicePixelRatio||1;canvas.width=w*pixel;canvas.height=h*pixel;ctx.scale(pixel,pixel);ctx.font="12px system-ui";ctx.fillStyle="#9eacc7";
 if(!a.length){ctx.fillText("Дані ще накопичуються",16,28);return}
 const values=a.map(r=>r[1]),low=Math.min(...values)-.03,hi=Math.max(...values)+.03,left=70,right=w-12,top=12,bottom=h-28,min=low,max=hi;
 for(let i=0;i<=4;i++){const y=top+(bottom-top)*i/4;ctx.strokeStyle="#26344e";ctx.beginPath();ctx.moveTo(left,y);ctx.lineTo(right,y);ctx.stroke();ctx.fillText("$"+num(max-(max-min)*i/4,2),4,y+4)}
 ctx.strokeStyle="#7ce0b6";ctx.lineWidth=2;ctx.beginPath();a.forEach((p,i)=>{const x=left+(right-left)*(p[0]-a[0][0])/Math.max(a.at(-1)[0]-a[0][0],1),y=top+(bottom-top)*(max-p[1])/(max-min);(i===0||(tab==="paper"&&p[0]-a[i-1][0]>300000))?ctx.moveTo(x,y):ctx.lineTo(x,y)});ctx.stroke();
 ctx.fillStyle="#9eacc7";ctx.fillText(new Date(a[0][0]).toLocaleDateString("uk-UA"),left,h-5);const end=new Date(a.at(-1)[0]).toLocaleDateString("uk-UA");ctx.fillText(end,Math.max(left,right-ctx.measureText(end).width),h-5)}
function paperOverview(d){
 const active=d.strategies.filter(x=>x.trades>0||x.open_positions>0);
 const best=d.strategies.find(x=>x.strategy===d.best_strategy)||[...active].sort((a,b)=>b.pnl-a.pnl)[0];
 const current=d.strategies.find(x=>x.strategy===paperSelected)||best||d.strategies[0];
 if(!current)return panel("Paper","<p>Немає портфелів.</p>");
 paperSelected=current.strategy;selected=current.strategy;
 const rows=[...d.strategies].sort((a,b)=>{
  if(strategySort==="name")return a.label.localeCompare(b.label,"uk");
  if(strategySort==="trades")return b.trades-a.trades;
  if(strategySort==="dd")return a.max_dd_pct-b.max_dd_pct;
  const aActive=Boolean(a.trades||a.open_positions),bActive=Boolean(b.trades||b.open_positions);
  return Number(bActive)-Number(aActive)||b.pnl-a.pnl;
 });
 const bestBox=best?'<div class="best-card"><div><span class="eyebrow">ЛІДЕР СЕРЕД АКТИВНИХ</span><strong>'+esc(best.label)+'</strong></div><div><strong class="'+tone(best.pnl)+'">'+esc(signedMoney(best.pnl))+'</strong><small>Сумарний PnL</small></div><button class="subtle" id="best-strategy" data-id="'+esc(best.strategy)+'">Відкрити ↗</button></div>':'<div class="best-card"><div><strong>Очікуємо перші угоди</strong><small>11 незалежних paper-портфелів</small></div></div>';
 let out='<div class="paper-heading"><div><h2>Paper-портфелі</h2><p class="muted">Окремий банк для кожної стратегії · '+esc(d.status.wallets??new Set(Object.values(d.groups).flat()).size)+' адрес під моніторингом</p></div>'+bestBox+'</div>';
 const comparison='<section class="panel strategies-panel"><div class="panel-top"><h2>Порівняння стратегій</h2><label class="control-label">Сортування <select id="strategy-sort">'+option("pnl","PnL: активні першими",strategySort)+option("trades","Кількість угод",strategySort)+option("dd","Мін. просадка",strategySort)+option("name","Назва",strategySort)+'</select></label></div>'+
 table(["Стратегія","Equity","PnL заг. $","Закриті $","Відкриті $","ROI","Закр. / відкр.","Win rate","Просадка"],rows.map(s=>{
   const chosen=s.strategy===paperSelected;
   const tags=(s.strategy===best?.strategy?' <span class="leader-tag">Лідер</span>':'')+(!s.trades&&!s.open_positions?' <span class="muted">Без угод</span>':'');
   const cells=['<button class="strategy-link'+(chosen?' chosen':'')+'" data-strategy="'+esc(s.strategy)+'" aria-pressed="'+chosen+'">'+esc(s.label)+tags+'</button>',esc(money(s.equity)),pnl(s.pnl),pnl(s.realized_pnl),pnl(s.open_pnl),pnl(s.roi_pct,"%"),esc(s.trades+" / "+s.open_positions),esc(s.win_rate==null?"—":pct(s.win_rate)),esc(pct(s.max_dd_pct))];
   return '<tr class="'+(chosen?'selected-row':'')+'">'+cells.map(x=>'<td>'+x+'</td>').join("")+'</tr>';
 }))+'<p class="note">Обери стратегію в таблиці — її показники, графік і журнал зміняться разом. Портфелі стартували в різні дати.</p></section>';
 const c=current,open=d.positions[c.strategy]||[];
 out+='<section id="strategy-detail" class="panel detail-panel"><div class="detail-title"><div><span class="eyebrow">ОБРАНА СТРАТЕГІЯ</span><h2>'+esc(c.label)+'</h2><p class="muted">Початок: '+esc(date(c.started_at))+' · Стартовий банк '+esc(money(c.capital))+'</p></div><select id="strategy" aria-label="Обрана стратегія">'+d.strategies.map(s=>option(s.strategy,s.label,paperSelected)).join("")+'</select></div>'+
 '<div class="kpis focused-kpis">'+kpi("Equity",money(c.equity),"Поточна вартість портфеля")+
 kpi("Сумарний PnL",signedMoney(c.pnl),"Закриті + відкриті",tone(c.pnl))+
 kpi("Закриті угоди",signedMoney(c.realized_pnl),c.trades+" завершених",tone(c.realized_pnl))+
 kpi("Відкриті позиції",signedMoney(c.open_pnl),c.open_positions+" позицій · за ціною спостереження",tone(c.open_pnl))+'</div>'+
 '<div class="pnl-equation"><span><small>Закритий PnL</small><b class="'+tone(c.realized_pnl)+'">'+esc(signedMoney(c.realized_pnl,4))+'</b></span><span class="operator">+</span><span><small>Відкритий PnL</small><b class="'+tone(c.open_pnl)+'">'+esc(signedMoney(c.open_pnl,4))+'</b></span><span class="operator">=</span><span><small>Сумарний PnL</small><b class="'+tone(c.pnl)+'">'+esc(signedMoney(c.pnl,4))+'</b></span></div>'+
 '<p class="note">Закриті угоди: PnL після сплачених комісій і funding. Відкриті позиції: оцінка за останньою доступною ціною з комісією входу та funding, без майбутньої комісії виходу. Суми в таблицях можуть відрізнятися на копійки через округлення.</p>'+
 (Math.abs(c.accounting_delta||0)>0.0001?'<p class="error">Розбіжність обліку: '+esc(signedMoney(c.accounting_delta,6))+'</p>':'')+
 '<div class="detail-grid summary-grid">'+[['ROI',pct(c.roi_pct)],['Win rate',c.win_rate==null?"—":pct(c.win_rate)],['Макс. просадка',pct(c.max_dd_pct)],['Profit Factor',c.profit_factor==null?(c.trades>0&&c.realized_pnl>0?"Без збитків":"—"):num(c.profit_factor)],['Комісії',money(c.fees)],['Funding',signedMoney(c.funding,4)],['Сигнали',c.signals],['Баланс без нереаліз. PnL',money(c.cash_balance)]].map(([k,v])=>'<p>'+esc(k)+': <strong>'+esc(v)+'</strong></p>').join("")+'</div>'+
 '<div class="chart-title"><h3>Динаміка equity · '+esc(c.label)+'</h3><span class="muted">Час за Києвом</span></div><canvas id="chart" class="chart" aria-label="Графік equity"></canvas></section>';
 out+=comparison;
 out+=panel("Відкриті позиції · "+c.label,open.length?table(["Монета","Напрям","Відкрито","Ціна входу","Поточна ціна","Номінал","PnL відкритий, $","Funding, $","Гаманець"],open.map(p=>tr([esc(p.coin),esc(directionLabel(p.side)),esc(date(p.t)),esc(num(p.entry,4)),esc(num(p.mark_price,4)),esc(money(p.notional)),pnl(p.net_pnl),pnl(p.funding),'<span title="'+esc(p.wallet)+'">'+esc(addr(p.wallet))+'</span>']))):'<p class="empty">Немає відкритих позицій.</p>');
 out+=paperTradeJournal(d,c);
 out+='<section class="panel reset-panel"><div><h2>Скидання paper-статистики</h2><p class="note">За потреби почни новий експеримент. Скидання створює резервну копію SQLite, не видаляє рейтинг гаманців, shadow-статистику чи історичний бек-тест.</p></div><div class="reset-actions"><button id="reset-selected" class="danger-button" '+(resetBusy?"disabled":"")+'>Скинути обрану стратегію</button><button id="reset-all" class="danger-button" '+(resetBusy?"disabled":"")+'>Скинути всі портфелі</button></div>'+(actionMessage?'<p class="note" role="status">'+esc(actionMessage)+'</p>':'')+'</section>';
 return out;
}
function paperTradeJournal(d,c){
 const p=d.trade_page;
 const ready=p?.strategy===c.strategy&&p.filters.coin===tradeCoin&&p.filters.direction===tradeDirection&&p.filters.result===tradeResult&&p.filters.sort===tradeSort&&p.page===paperPage&&p.page_size===pageSize;
 const coins=p?.strategy===c.strategy?p.coins:[];
 const options=[...new Set([...coins,...(tradeCoin!=="all"?[tradeCoin]:[])])];
 let html='<section class="panel journal" id="journal"><div class="panel-top"><div><h2>Закриті угоди · '+esc(c.label)+'</h2><p class="muted">Всього '+esc(c.trades)+' · збережено '+esc(c.retained_trades??0)+' · сума закритого PnL '+esc(signedMoney(c.realized_pnl,4))+'</p></div></div>'+
 '<div class="trade-filters">'+
 '<label class="control-label">Монета<select id="trade-coin">'+option("all","Усі монети",tradeCoin)+options.map(x=>option(x,x,tradeCoin)).join("")+'</select></label>'+
 '<label class="control-label">Напрям<select id="trade-direction">'+option("all","Усі",tradeDirection)+option("LONG","LONG",tradeDirection)+option("SHORT","SHORT",tradeDirection)+'</select></label>'+
 '<label class="control-label">Результат<select id="trade-result">'+option("all","Усі",tradeResult)+option("win","Прибуткові",tradeResult)+option("loss","Збиткові",tradeResult)+option("flat","Нульові",tradeResult)+'</select></label>'+
 '<label class="control-label">Сортування<select id="trade-sort">'+option("latest","Новіші",tradeSort)+option("oldest","Старіші",tradeSort)+option("pnl_desc","PnL ↓",tradeSort)+option("pnl_asc","PnL ↑",tradeSort)+'</select></label>'+
 '<label class="control-label">На сторінці<select id="page-size">'+[10,20,50,100].map(n=>option(String(n),String(n),String(pageSize))).join("")+'</select></label></div>';
 if(c.omitted_trades>0)html+='<p class="note">Через ліміт зберігання '+esc(c.omitted_trades)+' старих угод відсутні у журналі. Їхній PnL '+esc(signedMoney(c.omitted_pnl,4))+' залишається в загальному показнику.</p>';
 if(!ready)return html+'<p class="empty">Завантаження історії обраної стратегії…</p></section>';
 html+='<div class="filtered-total"><span>Знайдено '+esc(p.filtered_count)+' угод</span><span>Сума відфільтрованих угод: <b class="'+tone(p.filtered_pnl)+'">'+esc(signedMoney(p.filtered_pnl,4))+'</b></span></div>';
 html+=p.items.length?table(["Монета","Напрям","Відкриття","Закриття","Вхід","Вихід","PnL $","Комісії $","Funding $","Причина","Гаманець"],p.items.map(t=>tr([esc(t.coin),esc(directionLabel(t.side)),esc(date(t.start)),esc(date(t.end)),esc(num(t.entry,4)),esc(num(t.exit,4)),pnl(t.pnl),esc(num(t.fees,4)),pnl(t.funding),esc(reasonLabel(t.reason)),'<span title="'+esc(t.wallet)+'">'+esc(addr(t.wallet))+'</span>']))):'<p class="empty">Немає угод за вибраним фільтром.</p>';
 html+='<div class="pagination"><button id="page-prev" '+(p.page<=1?'disabled':'')+'>← Попередня</button><span>Сторінка '+esc(p.page)+' / '+esc(p.pages)+'</span><button id="page-next" '+(p.page>=p.pages?'disabled':'')+'>Наступна →</button></div>';
 return html+'</section>';
}
async function resetPaper(scope){
 if(resetBusy)return;
 const label=scope==="all"?"ВСІ paper-портфелі":paper?.strategies.find(s=>s.strategy===scope)?.label||scope;
 const confirmation=window.prompt("Скинути "+label+"? Закриті та відкриті paper-угоди обраного обсягу буде очищено, баланс повернеться до початкового. Створюється резервна копія. Для підтвердження введи RESET");
 if(confirmation!=="RESET")return;
 resetBusy=true;actionMessage="Створюється резервна копія…";render();
 try{
  const response=await fetch("/api/paper/reset",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({strategy:scope,confirmation})});
  const body=await response.json();
  if(!response.ok)throw Error(response.status===409?"Сканування триває. Спробуй після завершення циклу.":body.detail||response.status);
  actionMessage="Скинуто портфелів: "+body.reset.length+". Резервна копія: "+body.backup;paperPage=1;tradeCoin="all";tradeDirection="all";tradeResult="all";
 }catch(e){actionMessage="Не скинуто: "+e.message}
 finally{resetBusy=false;render();refresh()}
}
function attachPaperControls(){
 document.querySelectorAll("[data-strategy]").forEach(b=>b.onclick=()=>pickPaper(b.dataset.strategy,true));
 const best=el("best-strategy");if(best)best.onclick=()=>pickPaper(best.dataset.id,true);
 const select=el("strategy");if(select)select.onchange=()=>pickPaper(select.value);
 const ss=el("strategy-sort");if(ss)ss.onchange=()=>{strategySort=ss.value;render()};
 const handlers={"trade-coin":v=>tradeCoin=v,"trade-direction":v=>tradeDirection=v,"trade-result":v=>tradeResult=v,"trade-sort":v=>tradeSort=v,"page-size":v=>pageSize=Number(v)};
 Object.entries(handlers).forEach(([id,handle])=>{const node=el(id);if(node)node.onchange=()=>{handle(node.value);paperPage=1;render();refresh()}});
 const prev=el("page-prev"),next=el("page-next");if(prev)prev.onclick=()=>{paperPage=Math.max(1,paperPage-1);render();refresh()};if(next)next.onclick=()=>{paperPage++;render();refresh()};
 const reset=el("reset-selected"),all=el("reset-all");if(reset)reset.onclick=()=>resetPaper(paperSelected);if(all)all.onclick=()=>resetPaper("all");
}
function render(){
 const d=tab==="backtest"?back:paper;
 if(tab==="backtest")selected=backSelected;
 else if(tab==="intelligence")selected=intelSelected;
 else if(tab==="paper"&&paperSelected)selected=paperSelected;
 if(d?.strategies&&!d.strategies.some(x=>x.strategy===selected))selected=d.strategies[0]?.strategy||"direct";
 const s=paper?.status?.state;el("state").textContent=s==="ok"?"● Сканер активний":s==="partial"?"● Часткові дані":s==="error"?"● Помилка API":s==="scanning"?"● Сканування":"● Очікування";
 el("notice").textContent=error|| (tab==="backtest"?"Історичний replay: окремі $200 для кожної стратегії; не прогноз прибутку.": "Paper: ціни спостереження, реальні ордери вимкнено. Останнє сканування: "+date(paper?.status?.last_scan));
 if(!d){el("content").innerHTML='<div class="panel">Дані ще не завантажені.</div>';return}
 let html="";
 if(tab==="paper"){html=paperOverview(d)}
 else if(tab==="backtest"){
  const active=d.strategies.filter(x=>x.trades>0||x.open_positions>0);
  const best=[...(active.length?active:d.strategies)].sort((a,b)=>b.pnl-a.pnl)[0], current=d.strategies.find(x=>x.strategy===selected)||best, isBack=tab==="backtest";
  html='<div class="kpis">'+kpi("Банк / стратегія",money(current.capital),"Незалежні портфелі")+kpi("PnL обраної",signedMoney(current.pnl),current.label,tone(current.pnl))+kpi("Угоди обраної",current.trades,current.label)+
   kpi(isBack?"Гаманці отримано":"Гаманці в моніторингу",isBack?d.received_wallets:paper.status.wallets??new Set(Object.values(paper.groups).flat()).size,isBack?"З "+d.requested_wallets:"Рейтинг: "+date(paper.rank_cutoff))+"</div>";
  if(isBack)html+=panel("Період дослідження",'<p>Навчання: '+esc(date(d.start))+' — '+esc(date(d.split))+'</p><p>Тест: '+esc(date(d.split))+' — '+esc(date(d.end))+'</p><p class="note">5-хв. свічки · затримка ≥ '+esc(d.delay_min_seconds)+' с · комісія '+esc(num(d.config.fee*100,3))+'% за сторону · прослизання '+esc(num(d.config.slippage*100,3))+'%.</p><p class="note">Вибірка з поточного лідерборду, а не історичного складу; можливе зміщення. Обмежена історія fill; результати не є гарантією.</p>');
  else html+=panel("Режим роботи",'<p>Початкові 8 стратегій збережено. Нові портфелі стартують окремо у v1.1; порівнюйте результати з урахуванням дати старту.  Adaptive Copy оновлює список за завершеними shadow-угодами попереднього циклу. Застарілі входи блокуються.</p>');
  html+=panel("Порівняння стратегій",strategyTable(d))+chartPanel(d)+trades(d);
 }else if(tab==="intelligence"){
 html=renderIntelligence(d);
 }else if(tab==="wallets"){
 const good=new Set(d.groups.good),bad=new Set(d.groups.bad);
 html=panel("Рейтинг гаманців",'<p class="note">Лише повністю завершені позиції BTC, ETH, SOL, HYPE, XRP, DOGE; рейтинг не враховує funding трейдера.</p>'+table(["Гаманець","Score","Цикли","Win rate","PF","Сер. дохід","Хв утримання","Група"],d.ranking.map(r=>tr(['<span title="'+esc(r.wallet)+'">'+esc(addr(r.wallet))+'</span>',esc(num(r.score)),esc(r.cycles),esc(num(r.win_rate)+"%"),esc(num(r.pf)),pnl(r.avg_return_pct,"%"),esc(num(r.hold_minutes,0)),esc(good.has(r.wallet)?"Copy":bad.has(r.wallet)?"Reverse":r.eligible?"Резерв":"Мало даних")]))));
 }else if(tab==="signals"){
 const rows=d.signals||[];html=panel("Останні сигнали",rows.length?table(["Час спостереження","Монета","Напрям","Дія","Гаманець","Номінал лідера","Затримка","Статус"],rows.map(e=>tr([esc(date(e.observed_at)),esc(e.coin),esc(e.side===1?"LONG":"SHORT"),esc(e.kind==="open"?"Вхід":"Вихід"),esc(addr(e.wallet)),esc(money(e.leader_notional)),esc(num(e.delay_seconds??((e.observed_at-e.t)/1000),0)+" с"),esc(disposition(e.disposition))]))):'<p class="muted">Очікуємо нові угоди гаманців.</p>');
 html+=panel("Відкриті Paper-позиції",table(["Стратегія","Монета","Напрям","Вхід","Номінал"],Object.entries(d.positions).flatMap(([k,ps])=>ps.map(p=>tr([esc(k),esc(p.coin),esc(p.side===1?"LONG":"SHORT"),esc(num(p.entry,4)),esc(money(p.qty*p.entry))])))));
 }else{
 html=panel("Стан сервісу",'<p>Режим: paper only · SQLite: '+esc(num(d.db_bytes/1048576,2))+' MB</p><p>Запити API: '+esc(d.status.api_requests)+'</p><p>Останнє сканування: '+esc(date(d.status.last_scan))+'</p><a class="action" href="/api/diagnostics/download">Завантажити JSON</a><p class="note" style="margin-top:12px">'+esc(JSON.stringify(d.status.errors||{}))+'</p>');
 }
 el("content").innerHTML=html;
 if(tab==="paper"){attachPaperControls();draw(d)}
 else {const select=el("strategy");if(select){select.onchange=()=>{selected=select.value;if(tab==="backtest")backSelected=selected;else intelSelected=selected;render()};if(tab==="backtest")draw(d)}}
 const ds=el("dimension");if(ds)ds.onchange=()=>{dimension=ds.value;render()};
}
let queuedRefresh=false;
async function refresh(){
 if(busy){queuedRefresh=true;return}
 busy=true;const requested=paperQuery(),requestedTab=tab;let errors=[];
 try{
 const data=await Promise.allSettled([fetchJson("/api/paper?"+requested),!back?fetchJson("/api/backtest"):Promise.resolve(back),requestedTab==="intelligence"?fetchJson("/api/intelligence"):Promise.resolve(intel)]);
 if(data[0].status==="fulfilled"){
   paper=data[0].value;
   if(requested===paperQuery()){
     if(paperSelected===null)paperSelected=paper.selected_strategy;
     if(paper.trade_page)paperPage=paper.trade_page.page;
   }
 }else errors.push("Paper: "+data[0].reason.message);
 if(data[1].status==="fulfilled")back=data[1].value;else if(tab==="backtest")errors.push("Бек-тест: "+data[1].reason.message);
 if(data[2].status==="fulfilled")intel=data[2].value;else if(tab==="intelligence")errors.push("Intelligence: "+data[2].reason.message);
 error=errors.join(" · ");
 }finally{busy=false;render();if(queuedRefresh){queuedRefresh=false;refresh()}}
}
const disposition=x=>({eligible:"Прийнято до фільтрів",exit:"Вихід",stale:"Застарілий",backlog:"Доганяння історії",same_scan_roundtrip:"Закрито в тому ж циклі"})[x]||"v1.0";
const regimeLabel=x=>({up:"Зростання",down:"Падіння",flat:"Флет",unknown:"Невідомий"})[x]||x;
const dimNames={coin:"Монета",wallet:"Гаманець",direction:"Напрям",regime:"Режим ринку",entry_delay:"Затримка входу (с)",exit_delay:"Затримка виходу (с)"};
function renderIntelligence(d){
 if(!intel)return panel("Intelligence",'<p class="muted">Дані ще не завантажено.</p>');
 const m=intel.monitor||{},h=intel.scan_history||{},a=intel.adaptive,l=intel.latency,lc=intel.last_cycle||{};
 let out='<div class="kpis">'+kpi("Застарілі входи",m.stale_opens??0,"Від v1.1")+
 kpi("Перерви сканування",h.gap_count??0,"За 7 днів")+
 kpi("Медіана входу",num(l.open.median,0)+" с","До "+intel.latency_sample+" останніх подій")+
 kpi("Adaptive-гаманці",a.selected.length+"/"+a.max_wallets,"За минулими shadow-угодами")+'</div>';
 out+=panel("Відновлення після перерв",'<div class="detail-grid">'+
 '<p>Останній цикл: <strong>'+esc(num(lc.duration_seconds,1))+' с</strong></p>'+
 '<p>Успішно опитані: <strong>'+esc(lc.successful_wallets??"—")+'</strong></p>'+
 '<p>Доганяють історію: <strong>'+esc(lc.backlog_wallets?.length??0)+'</strong></p>'+
 '<p>Входів пропущено через доганяння: <strong>'+esc(m.backlog_opens??0)+'</strong></p>'+
 '<p>Циклів з частковими даними: <strong>'+esc(m.partial_scans??0)+'</strong></p>'+
 '<p>Помилок funding: <strong>'+esc(m.funding_errors??0)+'</strong></p>'+
 '</div><p class="note">Ліміт віку входу: '+esc(intel.max_entry_age_seconds)+' с. Перерви — проміжки між успішно записаними скануваннями, не точний час відключень світла.</p>'+
 (h.gaps.length?table(["Від","До","Хвилин"],h.gaps.map(g=>tr([esc(date(g.from)),esc(date(g.to)),esc(num(g.seconds/60,1))]))):'<p class="muted">Перерв у вікні не виявлено.</p>'));
 out+=panel("Shadow-рейтинг гаманців",'<p class="note">Для кожного гаманця — окремі портфелі Copy і Reverse з v1.1. Історичні угоди не домальовуються. Adaptive допускає до 4 адрес після '+esc(a.minimum_trades)+' закритих Copy-угод, позитивного реалізованого PnL та PF ≥ '+esc(a.minimum_pf)+' (або без збитків). Список визначається до обробки поточного сканування.</p>'+
 table(["Гаманець","Copy угод","Copy PnL закр. $","Copy equity PnL $","Copy PF","Reverse угод","Reverse PnL закр. $","Adaptive"],intel.wallets.map(r=>tr(['<span title="'+esc(r.wallet)+'">'+esc(addr(r.wallet))+'</span>',esc(r.copy.trades),pnl(r.copy.realized_pnl),pnl(r.copy.pnl),esc(r.copy.profit_factor==null?(r.copy.trades&&r.copy.realized_pnl>0?"Без збитків":"—"):num(r.copy.profit_factor)),esc(r.reverse.trades),pnl(r.reverse.realized_pnl),r.selected?'<span class="badge positive">У списку</span>':'<span class="muted">Очікування / резерв</span>']))));
 out+=panel("Режими ринку · 30 хв",'<p class="note">Межі: ±'+esc(intel.regime_threshold_pct)+'%. Після прогалин — невідомий режим до накопичення безперервних спостережень.</p>'+
 table(["Монета","Режим","Зміна"],Object.entries(intel.regimes).map(([c,r])=>tr([esc(c),esc(regimeLabel(r.regime)),pnl(r.change_pct,"%")]))));
 out+=panel("Затримки сигналів",table(["Подія","Кількість","Медіана, с","P95, с","Макс., с"],["open","close"].map(k=>tr([k==="open"?"Вхід":"Вихід",esc(l[k].count),esc(num(l[k].median,1)),esc(num(l[k].p95,1)),esc(num(l[k].max,1))])))+
 '<p class="note">Спостережувана затримка сигналів, не гарантований час виконання. Прострочені сигнали також враховано.</p>');
 const b=intel.breakdowns[selected];
 const controls='<div class="filter"><select id="strategy" aria-label="Стратегія">'+d.strategies.map(s=>'<option value="'+esc(s.strategy)+'" '+(selected===s.strategy?"selected":"")+'>'+esc(s.label)+'</option>').join("")+'</select><select id="dimension" aria-label="Групування">'+Object.entries(dimNames).map(([k,v])=>'<option value="'+esc(k)+'" '+(k===dimension?"selected":"")+'>'+esc(v)+'</option>').join("")+'</select></div>';
 const rows=b?.[dimension]||[];
 out+=panel("Результативність угод",controls+'<p class="note">Збережені угоди: '+esc(b?.retained_trades??0)+' / '+esc(b?.lifetime_trades??0)+' за весь період. Групування за затримкою — описова статистика, не причинний ефект. Для старих угод режим і затримка виходу можуть бути невідомими.</p>'+
 (rows.length?table([dimNames[dimension],"Угоди","PnL, $","Сер. PnL, $","Win rate","PF"],rows.map(r=>tr([esc(dimension==="wallet"?addr(r.key):dimension==="regime"?regimeLabel(r.key):r.key),esc(r.trades),pnl(r.pnl),pnl(r.avg_pnl),esc(num(r.win_rate)+"%"),esc(num(r.profit_factor))]))):'<p class="muted">Ще немає закритих угод.</p>'));
 return out;
}
el("nav").addEventListener("click",e=>{const b=e.target.closest("button");if(!b)return;tab=b.dataset.tab;document.querySelectorAll("nav button").forEach(x=>x.classList.toggle("active",x===b));render();refresh()});
window.addEventListener("resize",()=>{if(tab==="paper"||tab==="backtest"){const d=tab==="paper"?paper:back;if(d)draw(d)}});refresh();setInterval(refresh,15000);
