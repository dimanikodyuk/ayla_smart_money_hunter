"use strict";
const el=id=>document.getElementById(id), esc=x=>String(x??"—").replace(/[&<>"']/g,m=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[m])),
 num=(x,n=2)=>x==null?"—":Number(x).toLocaleString("uk-UA",{minimumFractionDigits:n,maximumFractionDigits:n}),
 signed=(x,n=2)=>x==null?"—":(x>0?"+":"")+num(x,n), money=x=>"$"+num(x),
 tone=x=>x>0?"positive":x<0?"negative":"neutral", date=x=>x?new Date(x).toLocaleString("uk-UA",{timeZone:"Europe/Kyiv"}):"—",
 addr=x=>x?x.slice(0,8)+"…"+x.slice(-6):"—";
let tab="backtest",paper=null,back=null,selected="direct",busy=false,error="";
const $=s=>document.querySelector(s);
async function fetchJson(path){const r=await fetch(path,{cache:"no-store"});if(!r.ok)throw new Error(path+" ("+r.status+")");return r.json()}
function kpi(label,value,sub="",cls=""){return '<div class="kpi"><h3>'+esc(label)+'</h3><div class="big '+cls+'">'+esc(value)+'</div><div class="sub">'+esc(sub)+'</div></div>'}
function table(head,rows){return '<div class="table-wrap"><table><thead><tr>'+head.map(x=>'<th>'+esc(x)+'</th>').join("")+'</tr></thead><tbody>'+rows.join("")+'</tbody></table></div>'}
function tr(cells){return '<tr>'+cells.map(x=>'<td>'+x+'</td>').join("")+'</tr>'}
function pnl(x,suffix=""){return '<span class="'+tone(x)+'">'+esc(signed(x)+suffix)+'</span>'}
function panel(title,body){return '<section class="panel"><h2>'+esc(title)+'</h2>'+body+'</section>'}
const strategyTable=d=>table(["Стратегія","Баланс","PnL, $","ROI","Угоди","Win rate","Просадка","Комісії","Funding"],d.strategies.map(s=>tr([esc(s.label),esc(money(s.equity)),pnl(s.pnl),pnl(s.roi_pct,"%"),esc(s.trades),esc(s.win_rate==null?"—":num(s.win_rate)+"%"),esc(num(s.max_dd_pct)+"%"),esc(money(s.fees)),pnl(s.funding)])));
function chartPanel(d){return '<section class="panel"><div class="panel-top"><h2>Динаміка equity</h2><select id="strategy" aria-label="Стратегія">'+d.strategies.map(s=>'<option value="'+esc(s.strategy)+'" '+(selected===s.strategy?"selected":"")+'>'+esc(s.label)+'</option>').join("")+'</select></div><canvas id="chart" class="chart" aria-label="Графік equity"></canvas></section>'}
function trades(d){const rows=d.trades[selected]||[];return panel("Угоди — "+(d.strategies.find(s=>s.strategy===selected)?.label||selected),rows.length?table(["Монета","Напрям","Вхід","Вихід","PnL, $","Причина"],rows.slice(0,100).map(t=>tr([esc(t.coin),esc(t.side===1?"LONG":"SHORT"),esc(date(t.start)),esc(date(t.end)),pnl(t.pnl),esc(t.reason)]))):'<p class="muted">Угод ще немає.</p>')}
function draw(d){const canvas=el("chart");if(!canvas)return;const a=d.curves[selected]||[],ctx=canvas.getContext("2d"),w=canvas.clientWidth,h=canvas.clientHeight,pixel=devicePixelRatio||1;canvas.width=w*pixel;canvas.height=h*pixel;ctx.scale(pixel,pixel);ctx.font="12px system-ui";ctx.fillStyle="#9eacc7";
 if(!a.length){ctx.fillText("Дані ще накопичуються",16,28);return}
 const values=a.map(r=>r[1]),low=Math.min(...values)-.03,hi=Math.max(...values)+.03,left=70,right=w-12,top=12,bottom=h-28,min=low,max=hi;
 for(let i=0;i<=4;i++){const y=top+(bottom-top)*i/4;ctx.strokeStyle="#26344e";ctx.beginPath();ctx.moveTo(left,y);ctx.lineTo(right,y);ctx.stroke();ctx.fillText("$"+num(max-(max-min)*i/4,2),4,y+4)}
 ctx.strokeStyle="#7ce0b6";ctx.lineWidth=2;ctx.beginPath();a.forEach((p,i)=>{const x=left+(right-left)*i/Math.max(a.length-1,1),y=top+(bottom-top)*(max-p[1])/(max-min);i===0?ctx.moveTo(x,y):ctx.lineTo(x,y)});ctx.stroke();
 ctx.fillStyle="#9eacc7";ctx.fillText(new Date(a[0][0]).toLocaleDateString("uk-UA"),left,h-5);const end=new Date(a.at(-1)[0]).toLocaleDateString("uk-UA");ctx.fillText(end,Math.max(left,right-ctx.measureText(end).width),h-5)}
function render(){
 const d=tab==="backtest"?back:paper;
 const s=paper?.status?.state;el("state").textContent=s==="ok"?"● Сканер активний":s==="partial"?"● Часткові дані":s==="error"?"● Помилка API":s==="scanning"?"● Сканування":"● Очікування";
 el("notice").textContent=error|| (tab==="backtest"?"Історичний replay: окремі $200 для кожної стратегії; не прогноз прибутку.": "Paper: ціни спостереження, реальні ордери вимкнено. Останнє сканування: "+date(paper?.status?.last_scan));
 if(!d){el("content").innerHTML='<div class="panel">Дані ще не завантажені.</div>';return}
 let html="";
 if(tab==="backtest"||tab==="paper"){
  const best=[...d.strategies].sort((a,b)=>b.pnl-a.pnl)[0], isBack=tab==="backtest";
  html='<div class="kpis">'+kpi("Банк / стратегія",money(best.capital),"Незалежні портфелі")+kpi("Найкращий PnL",signed(best.pnl)+" $",best.label,tone(best.pnl))+kpi("Угоди",best.trades,"Найкраща стратегія")+
   kpi(isBack?"Гаманці отримано":"Гаманці в моніторингу",isBack?d.received_wallets:paper.status.wallets??new Set(Object.values(paper.groups).flat()).size,isBack?"З "+d.requested_wallets:"Рейтинг: "+date(paper.rank_cutoff))+"</div>";
  if(isBack)html+=panel("Період дослідження",'<p>Навчання: '+esc(date(d.start))+' — '+esc(date(d.split))+'</p><p>Тест: '+esc(date(d.split))+' — '+esc(date(d.end))+'</p><p class="note">5-хв. свічки · затримка ≥ '+esc(d.delay_min_seconds)+' с · комісія '+esc(num(d.config.fee*100,3))+'% за сторону · прослизання '+esc(num(d.config.slippage*100,3))+'%.</p><p class="note">Вибірка з поточного лідерборду, а не історичного складу; можливе зміщення. Обмежена історія fill; результати не є гарантією.</p>');
  else html+=panel("Режим роботи",'<p>Рейтинг зафіксовано при створенні Paper-сесії. Нові позиції копіюються тільки після спостереження сигналу; існуючі позиції лідерів не копіюються.</p>');
  html+=panel("Порівняння стратегій",strategyTable(d))+chartPanel(d)+trades(d);
 }else if(tab==="wallets"){
 const good=new Set(d.groups.good),bad=new Set(d.groups.bad);
 html=panel("Рейтинг гаманців",'<p class="note">Лише повністю завершені позиції BTC, ETH, SOL, HYPE, XRP, DOGE; рейтинг не враховує funding трейдера.</p>'+table(["Гаманець","Score","Цикли","Win rate","PF","Сер. дохід","Хв утримання","Група"],d.ranking.map(r=>tr(['<span title="'+esc(r.wallet)+'">'+esc(addr(r.wallet))+'</span>',esc(num(r.score)),esc(r.cycles),esc(num(r.win_rate)+"%"),esc(num(r.pf)),pnl(r.avg_return_pct,"%"),esc(num(r.hold_minutes,0)),esc(good.has(r.wallet)?"Copy":bad.has(r.wallet)?"Reverse":r.eligible?"Резерв":"Мало даних")]))));
 }else if(tab==="signals"){
 const rows=d.signals||[];html=panel("Останні сигнали",rows.length?table(["Час","Монета","Напрям","Дія","Гаманець","Номінал лідера"],rows.map(e=>tr([esc(date(e.observed_at)),esc(e.coin),esc(e.side===1?"LONG":"SHORT"),esc(e.kind==="open"?"Вхід":"Вихід"),esc(addr(e.wallet)),esc(money(e.leader_notional))]))):'<p class="muted">Очікуємо нові угоди гаманців.</p>');
 html+=panel("Відкриті Paper-позиції",table(["Стратегія","Монета","Напрям","Вхід","Номінал"],Object.entries(d.positions).flatMap(([k,ps])=>ps.map(p=>tr([esc(k),esc(p.coin),esc(p.side===1?"LONG":"SHORT"),esc(num(p.entry,4)),esc(money(p.qty*p.entry))])))));
 }else{
 html=panel("Стан сервісу",'<p>Режим: paper only · SQLite: '+esc(num(d.db_bytes/1048576,2))+' MB</p><p>Запити API: '+esc(d.status.api_requests)+'</p><p>Останнє сканування: '+esc(date(d.status.last_scan))+'</p><a class="action" href="/api/diagnostics/download">Завантажити JSON</a><p class="note" style="margin-top:12px">'+esc(JSON.stringify(d.status.errors||{}))+'</p>');
 }
 el("content").innerHTML=html;const select=el("strategy");if(select){select.onchange=()=>{selected=select.value;render()};draw(d)}
}
async function refresh(){if(busy)return;busy=true;try{const data=await Promise.all([fetchJson("/api/paper"),!back?fetchJson("/api/backtest"):Promise.resolve(back)]);paper=data[0];back=data[1];error=""}catch(e){error="Помилка завантаження: "+e.message}finally{busy=false;render()}}
el("nav").addEventListener("click",e=>{const b=e.target.closest("button");if(!b)return;tab=b.dataset.tab;document.querySelectorAll("nav button").forEach(x=>x.classList.toggle("active",x===b));render()});
window.addEventListener("resize",()=>{if(tab==="paper"||tab==="backtest"){const d=tab==="paper"?paper:back;if(d)draw(d)}});refresh();setInterval(refresh,15000);
