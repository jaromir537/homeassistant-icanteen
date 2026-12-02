class SWICanteenCard extends HTMLElement {
  setConfig(config) { this.config=config; this.tab="tyden"; this.selectedAccount=null; if(!this.shadowRoot)this.attachShadow({mode:"open"}); this.render(); }
  set hass(hass) { this._hass=hass; this.render(); }
  getCardSize(){return 10;}
  accounts(){
    const groups=new Map();
    for(const [id,state] of Object.entries(this._hass?.states||{})){
      const a=state.attributes||{};
      if(!id.startsWith("sensor.")||!a.icanteen_account_id||!a.icanteen_key)continue;
      if(!groups.has(a.icanteen_account_id))groups.set(a.icanteen_account_id,{id:a.icanteen_account_id,name:a.icanteen_account_name||"iCanteen",entities:{}});
      groups.get(a.icanteen_account_id).entities[a.icanteen_key]=id;
    }
    const list=[...groups.values()].sort((a,b)=>a.id.localeCompare(b.id));
    return list.map((a,i)=>({...a,label:this.config?.account_names?.[a.id]||((a.name==="iCanteen"||list.filter(b=>b.name===a.name).length>1)?a.name+" "+(i+1):a.name)}));
  }
  id(key){
    if(this.config?.entities)return this.config.entities[key]||"sensor.icanteen_"+key;
    const accounts=this.accounts();
    if(!accounts.length&&!this.config?.account)return "sensor.icanteen_"+key;
    const account=accounts.find(a=>a.id===this.selectedAccount);
    return account?.entities[key];
  }
  state(key){return this._hass?.states[this.id(key)];}
  value(key){const s=this.state(key)?.state; return !s||["unknown","unavailable"].includes(s)?"—":s;}
  cash(v){return v===null||v===undefined||v==="—"?"—":Number.isFinite(Number(v))?Number(v).toLocaleString("cs-CZ",{maximumFractionDigits:2})+" Kč":"—";}
  dayAction(parent,day,state,add){
    if(!this.config.enable_day_actions||!this._hass?.user?.is_admin||!this._hass?.services?.icanteen?.set_day)return;
    const id=state?.attributes?.icanteen_account_id;
    const meals=day.meals||[];
    const ids=meals.map(m=>String(m.meal_id||""));
    const known=day.menu_loaded&&meals.length>0&&ids.every(v=>/^\d+$/.test(v))&&new Set(ids).size===ids.length&&meals.every(m=>typeof m.ordered==="boolean");
    const hasOrder=meals.some(m=>m.ordered===true);
    const desired=!hasOrder;
    const pending=meals.filter(m=>m.ordered!==desired);
    const names=meals.map(m=>String(m.name||"").toLowerCase().trim());
    const valid=known&&pending.length>0&&pending.every(m=>m.can_change===true&&m.day_action===(desired?"make":"delete"))&&(desired?new Set(names).size===names.length&&names.every(n=>["přesnídávka","snídaně","oběd","svačina","večeře"].includes(n)):pending.every(m=>m.quantity===1));
    const key=id+":"+day.date;
    const b=add(parent,"button",desired?"Přihlásit celý den":"Odhlásit celý den",desired?"":"cancel");
    const localToday=new Date();const today=[localToday.getFullYear(),String(localToday.getMonth()+1).padStart(2,"0"),String(localToday.getDate()).padStart(2,"0")].join("-");
    b.type="button";b.disabled=!id||!valid||day.date<today||!!this._busy||["unknown","unavailable"].includes(state?.state);
    if(!valid)add(parent,"div","Změna není dostupná nebo stav není jednoznačný.","small");
    if(this._result?.key===key)add(parent,"div",this._result.text,this._result.ok?"ok":"warn");
    b.onclick=async()=>{
      const who=this.accounts().find(a=>a.id===id)?.label||state.attributes.icanteen_account_name||"iCanteen";
      if(!window.confirm((desired?"Přihlásit":"Odhlásit")+" celý den?\n"+who+" · "+day.date+"\n"+pending.map(m=>m.name).join(", ")))return;
      if(this._busy)return;
      this._busy=key;this._result=null;this.render();
      try{
        await this._hass.callService("icanteen","set_day",{account_id:id,day:day.date,meal_ids:ids,ordered:desired,confirm:true});
        this._result={key,ok:true,text:"Změna potvrzena jídelnou."};
      }catch(e){this._result={key,ok:false,text:"Změna nebyla plně potvrzena. "+(e?.message||"Ověřte stav v jídelně.")};}
      finally{this._busy=null;this.render();}
    };
  }
  render(){
    if(!this.shadowRoot||!this._hass)return;
    const root=this.shadowRoot; root.replaceChildren();
    const add=(parent,tag,text,cls)=>{let n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;parent.append(n);return n;};
    add(root,"style",`ha-card{padding:16px;background:#08131e;color:#e3f2ff;border:1px solid #28516c;border-radius:16px;font-family:inherit}
    h2{color:#69ccff;font-size:19px;margin:6px 0 14px} h3{color:#69ccff;margin:18px 0 8px;font-size:16px}
    .kicker{color:#69ccff;font-size:11px;letter-spacing:1.6px;font-weight:bold}
    .stats{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
    .stat,.day,.entry{background:#102334;border:1px solid #28516c;border-radius:10px;padding:10px}
    .small{font-size:12px;color:#a6bbc9;line-height:1.5}.big{font-size:20px;color:#69ccff;font-weight:700;margin-top:3px}
    .tabs{display:flex;gap:6px;flex-wrap:wrap;margin:15px 0} button,a.link{border:1px solid #34627e;background:#112c40;color:#86d8ff;padding:9px 10px;border-radius:8px;cursor:pointer;font:inherit;font-size:13px;text-decoration:none}
    button.active{background:#235878;color:white} button.cancel{color:#ffb1b1;border-color:#a44d59} button:disabled{opacity:.5;cursor:not-allowed} .day{margin-bottom:8px} .meal{border-top:1px solid #28516c;padding:9px 0;line-height:1.5}
    .meal:first-of-type{border-top:0}.line{display:flex;justify-content:space-between;gap:8px;align-items:start}.ok{color:#70e1ac}.warn{color:#ffb36b}
    .entry{margin:6px 0;overflow-wrap:anywhere}.actions{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0} details>summary{cursor:pointer;color:#69ccff} .empty{color:#a6bbc9;padding:10px 0}`);
    const card=add(root,"ha-card");
    add(card,"div","ICANTEEN • STRAVOVÁNÍ","kicker");add(card,"h2",this.config.title||"Školní stravování");
    const accounts=this.accounts();
    if(!this.config.entities&&accounts.length){
      const fixed=this.config.account;
      if(fixed){
        const matches=accounts.filter(a=>a.id===fixed||a.name===fixed);
        if(matches.length!==1){add(card,"div","Účet nebyl jednoznačně nalezen.","warn");return;}
        this.selectedAccount=matches[0].id;
      }else if(!accounts.some(a=>a.id===this.selectedAccount)){
        this.selectedAccount=accounts.find(a=>a.entities.kredit==="sensor.icanteen_kredit")?.id||accounts[0].id;
      }
      if(!fixed&&accounts.length>1){
        const selector=add(card,"div",undefined,"tabs");
        for(const a of accounts){
          const b=add(selector,"button",a.label,a.id===this.selectedAccount?"active":"");
          b.type="button";b.onclick=()=>{this.selectedAccount=a.id;this.render();};
        }
        const totals=accounts.map(a=>this._hass.states[a.entities.utrata_mesic]?.state);
        const valid=v=>v!=null&&v.trim()!==""&&Number.isFinite(Number(v));
        const count=totals.filter(valid).length;
        add(card,"div","Celkem objednané stravné – tento měsíc: "+(count===accounts.length?this.cash(totals.reduce((sum,v)=>sum+Number(v),0)):"—")+" ("+count+"/"+accounts.length+" účtů dostupných)","small");
      }
      add(card,"div",accounts.find(a=>a.id===this.selectedAccount)?.label||"","small");
    }else if(this.config.account&&!this.config.entities){
      add(card,"div","Účet zatím není dostupný.","warn");return;
    }
    let stats=add(card,"div",undefined,"stats");
    for(const [label,key,monetary] of [["Kredit","kredit",true],["Zbývá do limitu","zbyva",true],["Objednáno do","objednano_do",false],["Objednané stravné – měsíc","utrata_mesic",true],["Limit","limit",true],["Poslední stravné","posledni_platba_stravne",true]]){
      const stat=add(stats,"div",undefined,"stat");add(stat,"div",label,"small");add(stat,"div",monetary?this.cash(this.value(key)):this.value(key),"big");
      if(key.startsWith("posledni"))add(stat,"div",this.state(key)?.attributes?.date||"","small");
    }
    const tabs=add(card,"div",undefined,"tabs");
    const options=[["dnes","Dnes"],["zitra","Zítra"],["tyden","Tento týden"],["pristi_tyden","Příští týden"],["mesic","Měsíc"],["platby","Platby"],["objednavky","Objednávky"],["historie","Historie"]];
    for(const [key,label] of options){let b=add(tabs,"button",label,key===this.tab?"active":"");b.type="button";b.onclick=()=>{this.tab=key;this.render();};}
    const isMenu=["dnes","zitra","tyden","pristi_tyden","mesic"].includes(this.tab);
    if(isMenu){
      const state=this.state("jidelnicek_"+this.tab);
      const days=state?.attributes?.days||[];
      const costKey={dnes:"utrata_dnes",tyden:"utrata_tyden",pristi_tyden:"utrata_pristi_tyden",mesic:"utrata_mesic"}[this.tab];
      if(costKey)add(card,"div","Cena objednané stravy: "+this.cash(this.value(costKey)),"small");
      if(!days.length)add(card,"div","Jídelníček není dostupný.","empty");
      for(const day of days){
        const d=add(card,"div",undefined,"day");
        const line=add(d,"div",undefined,"line");add(line,"strong",day.label);if(!day.menu_loaded)add(line,"span","Menu neověřeno","small");
        if(!day.meals?.length)add(d,"div","Žádná dostupná data.","empty");
        for(const m of day.meals||[]){
          const meal=add(d,"div",undefined,"meal");
          const l=add(meal,"div",undefined,"line");
          add(l,"strong",m.name||"Jídlo");add(l,"strong",this.cash(m.price??m.order_total));
          if(m.food)add(meal,"div",m.food);else add(meal,"div","Složení menu nedostupné","small");
          add(meal,"div","Alergeny: "+(m.allergens?.length?m.allergens.join(", "):"neuvedeny"),"small");
          add(meal,"div",(m.status||"Nezjištěno")+(m.quantity!=null?" · "+m.quantity+" ks":"")+(m.issued!=null?" · vydáno "+m.issued+" ks":""),m.ordered===true?"ok":"small");
          for(const t of m.timings||[])add(meal,"div",t,"small");
          if(m.reason)add(meal,"div",m.reason,"warn");
        }
        this.dayAction(d,day,state,add);
      }
    }else{
      const state=this.state(this.tab);const rows=state?.attributes?.rows||[];
      if(this.tab==="platby"){
        add(card,"div","Poslední školné: "+this.cash(this.value("posledni_platba_skolne"))+" · "+(this.state("posledni_platba_skolne")?.attributes?.date||"—"),"small");
      }
      add(card,"div","Rozsah dle výchozího filtru iCanteen.","small");
      if(!rows.length)add(card,"div","Žádná dostupná data.","empty");
      for(const r of rows.slice(0,150)){
        const e=add(card,"div",undefined,"entry"), l=add(e,"div",undefined,"line");
        add(l,"strong",r.date||"");add(l,"strong",this.cash(r.amount??r.price));
        add(e,"div",r.type||r.name||r.description||"");
        if(r.method||r.note)add(e,"div",[r.method,r.note].filter(Boolean).join(" · "),"small");
        if(r.ordered!=null||r.issued!=null)add(e,"div",`Objednáno: ${r.ordered??"—"} · Vydáno: ${r.issued??"—"}`,"small");
        if(r.food)add(e,"div",r.food,"small");
      }
      if(rows.length>150)add(card,"div","Zobrazeno 150 z "+rows.length+" položek.","small");
    }
    const actions=add(card,"div",undefined,"actions");
    const refresh=add(actions,"button","↻ Aktualizovat");
    refresh.onclick=async()=>{refresh.disabled=true;try{await this._hass.callService("homeassistant","update_entity",{entity_id:this.id("kredit")});}catch(e){refresh.textContent="Aktualizace selhala";}finally{refresh.disabled=false;}};
    const targetUrl=this.config.canteen_urls?.[this.selectedAccount]||((accounts.length<=1||this.config.account||this.config.entities)?this.config.canteen_url:null);
    if(targetUrl){try{const url=new URL(targetUrl);if(url.protocol==="https:"&&url.hostname==="strav.nasejidelna.cz"&&/^\/\d+(?:\/login)?\/?$/.test(url.pathname)){const link=add(actions,"a","Správa objednávek na iCanteen","link");link.href=url.href;link.target="_blank";link.rel="noopener noreferrer";}}catch(e){}}
    const sync=this.state("synchronizace");
    const f=s=>{if(!s||s==="—")return "—";const d=new Date(s);return Number.isNaN(+d)?s:d.toLocaleString("cs-CZ");};
    add(card,"div","Synchronizace účtu: "+f(this.value("synchronizace")),"small");
    add(card,"div","Poslední cyklus načítání menu: "+f(sync?.attributes?.menu_sync),"small");
    if(sync?.attributes?.errors?.length)add(card,"div",sync.attributes.errors.join(" · "),"warn");
    add(card,"div","Bankovní údaje nejsou ověřené. Celodenní změny jsou experimentální a vyžadují oprávnění správce.","small");
  }
}
if(!customElements.get("sw-icanteen-card"))customElements.define("sw-icanteen-card",SWICanteenCard);
