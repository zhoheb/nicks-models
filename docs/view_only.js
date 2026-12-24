(function(){
  var real=window.fetch.bind(window);
  function deny(){return Promise.resolve(new Response(JSON.stringify({ok:false,message:'This is a view-only copy, so changes are turned off.',data:{}}),{status:403,headers:{'Content-Type':'application/json'}}));}
  window.fetch=function(u,o){
    var s=String(u&&u.url||u);
    if(s.indexOf('/api/')===0){
      if(o&&o.method&&o.method.toUpperCase()!=='GET')return deny();
      var name=s.split('?')[0].slice(5).replace(/[^a-z0-9-]/gi,'_');
      return real('api/'+name+'.json',{cache:'no-cache'}).then(function(r){return r.ok?r:deny();});
    }
    return real(u,o);
  };
  document.addEventListener('DOMContentLoaded',function(){
    var b=document.getElementById('viewonly');if(!b)return;
    var t=new Date(b.dataset.saved);
    b.querySelector('span').textContent='Data as of '+t.toLocaleString('en-US',{timeZone:'America/New_York',weekday:'short',month:'short',day:'numeric',hour:'numeric',minute:'2-digit'})+' ET';
  });
})();
