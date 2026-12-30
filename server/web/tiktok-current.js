// Numero del video TikTok che si sta guardando (al centro dello schermo). Lo usano il server e l'app Android.
(()=>{
 const u=location.pathname.match(/\/(?:video|photo)\/(\d{15,})/);
 const mid=innerHeight/2;
 const v=[...document.querySelectorAll('video')].find(v=>{const r=v.getBoundingClientRect();return r.width>80&&r.top<=mid&&r.bottom>=mid});
 if(v)for(let e=v;e;e=e.parentElement){
  const m=(e.id||'').match(/^xgwrapper-\d+-(\d{15,})$/);
  if(m)return m[1];
 }
 const box=v&&(v.closest('[data-e2e^="video-slide"],[data-e2e="recommend-list-item-container"],article')||v);
 if(box&&!u){
  const k=Object.keys(box).find(k=>k.startsWith('__reactFiber$'));
  for(let f=k&&box[k],n=0;f&&n<40;f=f.return,n++){
   const p=f.memoizedProps||{};
   for(const o of [p.item,p.itemStruct,p.videoData,p.itemInfo&&p.itemInfo.itemStruct,p.data,p.video,p])
    if(o&&typeof o==='object')for(const c of [o.id,o.itemId,o.videoId,o.aweme_id])if(/^\d{15,}$/.test(String(c||'')))return String(c);
  }
 }
 return u?u[1]:'';
})()
