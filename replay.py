"""把一次模拟的轨迹（results/trace_*.json）做成可以在浏览器里回放的单个 HTML 文件。
python replay.py results/trace_utility_-_dev_0.json results/replay_utility.html"""
import json
import sys

from world import VILLAGERS, World

PAGE = """<!doctype html><meta charset="utf-8"><title>小镇回放</title>
<style>body{font-family:sans-serif;margin:16px}canvas{border:1px solid #888}#log{font-size:13px;white-space:pre}</style>
<canvas id="c"></canvas><br><input id="s" type="range" min="0" value="0" style="width:600px">
<button onclick="play=!play">播放/暂停</button> <span id="t"></span><br><small>绿：农田（左西田 右东田） 蓝：水井（上北井 下南井） 粉：市场 黄：住处（左西屋 右东屋）</small><div id="log"></div>
<script>
const G=__GRID__, T=__TRACE__, N=__NAMES__, Z=22, COL={'#':'#555','a':'#c9e7a1','b':'#c9e7a1','W':'#7cc4f0','V':'#7cc4f0','H':'#f2d29b','G':'#f2d29b','M':'#f5b5c8','.':'#fff'};
const c=document.getElementById('c'), x=c.getContext('2d'), s=document.getElementById('s');
c.width=G[0].length*Z; c.height=G.length*Z; s.max=T.length-1; let play=false;
function draw(i){
  G.forEach((row,r)=>[...row].forEach((ch,k)=>{x.fillStyle=COL[ch];x.fillRect(k*Z,r*Z,Z,Z)}));
  const f=T[i]; let log='';
  f.npcs.forEach(([r,k,alive,last],j)=>{
    x.fillStyle=alive?`hsl(${j*60},70%,40%)`:'#999'; x.beginPath(); x.arc(k*Z+Z/2+(j%3-1)*4,r*Z+Z/2+(j%2)*4,7,0,7); x.fill();
    x.fillStyle='#fff'; x.font='11px sans-serif'; x.fillText(N[j].slice(-1),k*Z+Z/2-5+(j%3-1)*4,r*Z+Z/2+4+(j%2)*4);
    log+=N[j]+(alive?'':'（已死亡）')+'：'+last+'\\n'});
  document.getElementById('t').textContent='第 '+i+' 步'; document.getElementById('log').textContent=log;
}
s.oninput=()=>draw(+s.value); setInterval(()=>{if(play&&+s.value<T.length-1){s.value=+s.value+1;draw(+s.value)}},150); draw(0);
</script>"""

if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit('用法：python replay.py results/trace_xxx.json 输出.html')
    with open(sys.argv[1], encoding='utf-8') as f:
        trace = json.load(f)
    names = [VILLAGERS[i][0] if i < len(VILLAGERS) else f'村民{i}' for i in range(len(trace[0]['npcs']))]
    html = (PAGE.replace('__GRID__', json.dumps(World().grid)).replace('__TRACE__', json.dumps(trace, ensure_ascii=False))
            .replace('__NAMES__', json.dumps(names, ensure_ascii=False)))
    with open(sys.argv[2], 'w', encoding='utf-8') as f:
        f.write(html)
    print('写好了', sys.argv[2])
