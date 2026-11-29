/* Deterministic layout in graph coordinates. Round order and provenance stay in the archive. */
function layoutGraph(columns, bands, edges) {
  const width = 156, step = 8, padding = 6;
  const boxes = new Map();
  for (const band of bands) for (const list of band.slots) for (const item of list) {
    boxes.set(item.id, {...item, incoming: [], outgoing: []});
  }
  const gutters = Array.from({length: columns.length + 1}, () => ({out:0, direct:0, in:0}));
  const routes = edges.map(edge => {
    const a = boxes.get(edge.viewFrom), b = boxes.get(edge.viewTo);
    const direct = a.slot + 1 === b.slot;
    const route = {edge, a, b, direct, start:a.outgoing.length, end:b.incoming.length};
    a.outgoing.push(route);
    b.incoming.push(route);
    if (direct) route.middle = gutters[b.slot].direct++;
    else {
      route.out = gutters[a.slot + 1].out++;
      route.in = gutters[b.slot].in++;
    }
    return route;
  });
  let x = 0;
  const starts = columns.map((_, i) => {
    const g = gutters[i];
    x += 34 + (g.out + g.direct + g.in) * step;
    const start = x;
    x += width;
    return start;
  });
  x += 34 + gutters.at(-1).out * step;
  const tracks = [];
  const bypasses = routes.filter(r => !r.direct);
  for (const r of bypasses) {
    r.ax = starts[r.a.slot] + width + 14 + r.out * step;
    r.bx = starts[r.b.slot] - 14 - r.in * step;
    r.lo = Math.min(r.ax, r.bx);
    r.hi = Math.max(r.ax, r.bx);
  }
  bypasses.sort((a,b) => a.lo - b.lo || a.hi - b.hi);
  for (const r of bypasses) {
    let row = tracks.findIndex(end => end + step < r.lo);
    if (row < 0) row = tracks.length;
    tracks[row] = r.hi;
    r.channel = 48 + row * step;
  }
  const labels = [];
  let y = 72 + tracks.length * step;
  for (const band of bands) {
    labels.push({text:band.label, y:y-12});
    let bottom = y + 40;
    for (const list of band.slots) {
      let dy = y;
      for (const item of list) {
        const b = boxes.get(item.id);
        const height = Math.max(40, (Math.max(b.incoming.length,b.outgoing.length)+2)*step);
        Object.assign(b, {x:starts[b.slot], y:dy, width, height});
        dy += height + 16;
      }
      bottom = Math.max(bottom, dy);
    }
    y = bottom + 40;
  }
  for (const r of routes) {
    const {a,b} = r;
    const fromY = a.y + 8 + r.start * step;
    const toY = b.y + 12 + r.end * step;
    const from = [a.x+a.width,fromY], to = [b.x,toY];
    if (r.direct) {
      const cx = from[0]+14+(gutters[b.slot].out+r.middle)*step;
      r.points = [from,[cx,fromY],[cx,toY],to];
    } else {
      r.points = [from,[r.ax,fromY],[r.ax,r.channel],[r.bx,r.channel],[r.bx,toY],to];
    }
  }
  return {boxes, routes, labels, starts, width:x, height:y, padding};
}

function graphGeometry(layout) {
  const boxes = [...layout.boxes.values()], segments = new Map();
  let nodeOverlaps = 0, nodeIntersections = 0, coincidentSegments = 0;
  for (let i=0;i<boxes.length;i++) for (let j=i+1;j<boxes.length;j++) {
    const a=boxes[i], b=boxes[j];
    if (a.x<b.x+b.width && b.x<a.x+a.width && a.y<b.y+b.height && b.y<a.y+a.height) nodeOverlaps++;
  }
  for (const route of layout.routes) for (let i=1;i<route.points.length;i++) {
    const [x,y]=route.points[i-1], [u,v]=route.points[i];
    if(x===u&&y===v)continue;
    const vertical=x===u, axis=vertical?x:y;
    const start=vertical?Math.min(y,v):Math.min(x,u), end=vertical?Math.max(y,v):Math.max(x,u);
    const key=(vertical?"x":"y")+axis;
    if(!segments.has(key))segments.set(key,[]);
    segments.get(key).push([start,end,route.edge.id]);
    for (const b of boxes) {
      if (b===route.a||b===route.b) continue;
      const p=layout.padding;
      const hit=vertical ? axis>=b.x-p && axis<=b.x+b.width+p && start<b.y+b.height+p && end>b.y-p :
        axis>=b.y-p && axis<=b.y+b.height+p && start<b.x+b.width+p && end>b.x-p;
      if(hit)nodeIntersections++;
    }
  }
  for (const intervals of segments.values()) {
    intervals.sort((a,b)=>a[0]-b[0]||a[1]-b[1]);
    for(let i=0;i<intervals.length;i++)for(let j=i+1;j<intervals.length&&intervals[j][0]<intervals[i][1];j++) {
      if(intervals[i][2]!==intervals[j][2])coincidentSegments++;
    }
  }
  return {nodeOverlaps,nodeIntersections,coincidentSegments};
}
