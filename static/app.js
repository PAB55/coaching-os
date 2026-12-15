'use strict';
const calculator=document.getElementById('calculator');
if(calculator){const val=(id,max=1e8)=>Math.min(max,Math.max(0,Number(document.getElementById('calc-'+id).value)||0));const fmt=new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',maximumFractionDigits:0});function calculate(){const revenue=val('clients',1000)*val('price')*12,profit=revenue*(1-val('variable',100)/100)-val('fixed'),net=profit-Math.max(0,profit)*val('tax',100)/100;for(const [key,v] of Object.entries({revenue,profit,net}))document.getElementById('calc-'+key).textContent=fmt.format(v)}calculator.addEventListener('input',calculate);calculate()}
for(const b of document.querySelectorAll('[data-confirm]'))b.addEventListener('click',e=>{if(!confirm(b.dataset.confirm))e.preventDefault()});
