"use strict";
const el=id=>document.getElementById(id), esc=x=>String(x??"—").replace(/[&<>"']/g,m=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[m])),
 num=(x,n=2)=>x==null?"—":Number(x).toLocaleString("uk-UA",{minimumFractionDigits:n,maximumFractionDigits:n}),
 signed=(x,n=2)=>x==null?"—":(x>0?"+":"")+num(x,n), money=x=>"$"+num(x),
 tone=x=>x>0?"positive":x<0?"negative":"neutral", date=x=>x?new Date(x).toLocaleString("uk-UA",{timeZone:"Europe/Kyiv"}):"—",
 addr=x=>x?x.slice(0,8)+"…"+x.slice(-6):"—";
let tab="paper",paper=null,back=null,intel=null,selected="direct",dimension="coin",busy=false,error="";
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
function render(){
 const d=tab==="backtest"?back:paper;
 if(d?.strategies&&!d.strategies.some(x=>x.strategy===selected))selected=d.strategies[0]?.strategy||"direct";
 const s=paper?.status?.state;el("state").textContent=s==="ok"?"● Сканер активний":s==="partial"?"● Часткові дані":s==="error"?"● Помилка API":s==="scanning"?"● Сканування":"● Очікування";
 el("notice").textContent=error|| (tab==="backtest"?"Історичний replay: окремі $200 для кожної стратегії; не прогноз прибутку.": "Paper: ціни спостереження, реальні ордери вимкнено. Останнє сканування: "+date(paper?.status?.last_scan));
 if(!d){el("content").innerHTML='<div class="panel">Дані ще не завантажені.</div>';return}
 let html="";
 if(tab==="backtest"||tab==="paper"){
  const active=d.strategies.filter(x=>x.trades>0||x.open_positions>0);
  const best=[...(active.length?active:d.strategies)].sort((a,b)=>b.pnl-a.pnl)[0], isBack=tab==="backtest";
  html='<div class="kpis">'+kpi("Банк / стратегія",money(best.capital),"Незалежні портфелі")+kpi("Найкращий PnL",active.length?signed(best.pnl)+" $":"—",active.length?best.label:"Угод ще немає",active.length?tone(best.pnl):"neutral")+kpi("Угоди",best.trades,"Найкраща стратегія")+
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
 el("content").innerHTML=html;const select=el("strategy");if(select){select.onchange=()=>{selected=select.value;render()};draw(d)}
 const ds=el("dimension");if(ds)ds.onchange=()=>{dimension=ds.value;render()};
}
async function refresh(){if(busy)return;busy=true;let errors=[];try{
 const data=await Promise.allSettled([fetchJson("/api/paper"),!back?fetchJson("/api/backtest"):Promise.resolve(back),tab==="intelligence"?fetchJson("/api/intelligence"):Promise.resolve(intel)]);
 if(data[0].status==="fulfilled")paper=data[0].value;else errors.push("Paper: "+data[0].reason.message);
 if(data[1].status==="fulfilled")back=data[1].value;else if(tab==="backtest")errors.push("Бек-тест: "+data[1].reason.message);
 if(data[2].status==="fulfilled")intel=data[2].value;else if(tab==="intelligence")errors.push("Intelligence: "+data[2].reason.message);
 error=errors.join(" · ");
 }finally{busy=false;render()}}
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
