(() => {
  const canvas = document.getElementById('rooms');
  const context = canvas.getContext('2d');
  if (!context) return;
  const controls = document.querySelector('.controls');
  const explanation = document.getElementById('explanation');
  let mode = 'wall';
  function line(points, stroke, width = 1.3, fill) {
    context.beginPath();
    points.forEach(([x,y], i) => i ? context.lineTo(x,y) : context.moveTo(x,y));
    if (fill) { context.closePath(); context.fillStyle = fill; context.fill(); }
    if (stroke) { context.strokeStyle = stroke; context.lineWidth = width; context.stroke(); }
  }
  function dot([x,y], color, radius) {
    context.fillStyle = color;
    context.beginPath(); context.arc(x,y,radius,0,Math.PI*2); context.fill();
  }
  function room(center, name, shared) {
    const fit = mode === 'objects' || shared;
    const edge = fit ? '#9bc7bd' : '#78919b';
    const opening = fit ? '#ffd1a2' : '#b2c1c3';
    const floor = fit ? '#284c50' : '#253d46';
    const wall = fit ? '#3b5e60' : '#334b54';
    const wallSide = fit ? '#324e54' : '#2e444e';
    const iso = (x,y,z) => [center + (x-y)*30, 118+(x+y)*14-z*33];
    const square = (a,b,c,d,fill,stroke=edge) => line([a,b,c,d],stroke,1.2,fill);
    const size = 3.6, height = 2.3;
    const rect = [iso(0,0,0),iso(size,0,0),iso(size,size,0),iso(0,size,0)];
    line(rect.map(([x,y])=>[x,y+5]), '#526f70', 1,'#1d3a41');
    line(rect, edge, 1.4, floor);
    for(let i=.6;i<size;i+=.6){
      line([iso(i,0,0),iso(i,size,0)],'#53716f',.65);
      line([iso(0,i,0),iso(size,i,0)],'#53716f',.65);
    }
    square(iso(0,0,0),iso(size,0,0),iso(size,0,height),iso(0,0,height),wall);
    square(iso(0,0,0),iso(0,size,0),iso(0,size,height),iso(0,0,height),wallSide);
    const door=(onBack,start)=>{
      const at = (s,z)=>onBack?iso(s,0,z):iso(0,s,z);
      square(at(start,0),at(start+.67,0),at(start+.67,1.50),at(start,1.50),'#223f46',opening);
      line([at(start+.1,0),at(start+.1,1.37),at(start+.60,1.37)],opening,.8);
      dot(at(start+.49,.64),opening,1.6);
      return at(start+.33,1.52);
    };
    const first=door(true,.53);
    const second=shared?door(true,2.38):door(false,2.05);
    if(mode==='wall'){
      const firstHost=iso(1.76,0,2.13);
      const secondHost=shared?firstHost:iso(0,2.57,2.12);
      for(const [a,b] of [[first,firstHost],[second,secondHost]]){
        context.setLineDash([3,3]);line([a,b],opening,1.35);context.setLineDash([]);
        dot(a,opening,2.4);dot(b,opening,3.3);
      }
    }
    context.textAlign='center';context.fillStyle=fit?'#ebf1e6':'#c4d3d1';
    context.font='600 16px Arial, sans-serif';context.fillText('Room '+name,center,245);
    context.font='12px monospace';
    context.fillStyle=fit?'#b1d9cc':'#a0b3b5';
    context.fillText(mode==='objects'?'2 doors':shared?'1 host wall':'2 host walls',center,265);
  }
  function draw() {
    const w = Math.max(1,canvas.clientWidth);
    const scale = Math.min(window.devicePixelRatio || 1,3) * w/640;
    canvas.width=Math.round(640*scale);canvas.height=Math.round(285*scale);
    context.setTransform(canvas.width/640,0,0,canvas.height/285,0,0);
    context.clearRect(0,0,640,285);context.lineJoin='round';context.lineCap='round';
    room(162,'A',true);room(478,'B',false);
  }
  controls.hidden=false;
  controls.addEventListener('click',event=>{
    const button=event.target.closest('button[data-mode]');
    if(!button) return;
    mode=button.dataset.mode;
    for(const item of controls.querySelectorAll('button')) item.setAttribute('aria-pressed',String(item===button));
    explanation.textContent=mode==='wall'?'Only room A has two doors on the same wall.':'Both rooms match the observation of two doors.';
    draw();
  });
  if('ResizeObserver' in window) new ResizeObserver(draw).observe(canvas.parentElement);
  else window.addEventListener('resize',draw);
  draw();
})();
