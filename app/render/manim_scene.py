"""Original concept-first Manim animations."""
import json,os,numpy as np
from manim import *
SCENES=json.loads(open(os.environ["YVD_SCENES_FILE"],encoding="utf-8").read())
config.pixel_width=int(os.getenv("YVD_WIDTH","1920"));config.pixel_height=int(os.getenv("YVD_HEIGHT","1080"));config.frame_width=config.frame_height*config.pixel_width/config.pixel_height;config.frame_rate=30;config.background_color="#090D18"
B="#55C7F7";G="#FFD166";P="#FF6B9A";N="#72E0A4";W="#F3F6FF";M="#A8B3C7"
def t(s,size=25,color=W):return Text(str(s)[:68],font="DejaVu Sans",font_size=size,color=color)
class ExplainerScene(Scene):
 def construct(self):
  for x in SCENES:
   start=self.time;self.clear();h=t(x.get("title","The idea"),34,G).to_edge(UP,buff=.4)
   if config.frame_width<9.5:h.scale_to_fit_width(config.frame_width*.88)
   r=Line(LEFT*min(5.8,config.frame_width*.42),RIGHT*min(5.8,config.frame_width*.42),color="#25334B").next_to(h,DOWN,buff=.18)
   self.play(FadeIn(h,shift=DOWN*.15),Create(r),run_time=.6);v=self.visual(x)
   if config.frame_width<9.5:v.scale_to_fit_width(config.frame_width*.82)
   c=t(x.get("on_screen_text") or x.get("visual_description",""),19,M).scale_to_fit_width(config.frame_width*.88).to_edge(DOWN,buff=.3);self.play(FadeIn(c),run_time=.3)
   wait=float(x.get("duration",8))-(self.time-start)
   if wait>0:self.wait(wait)
 def visual(self,x):
  k=x.get("visual_type","concept");return {"neural_network":self.network,"graph":self.graph,"vector":self.vectors,"matrix":self.matrix,"timeline":self.timeline,"equation":lambda:self.equation(x),"comparison":lambda:self.compare(x),"flow":self.flow}.get(k,lambda:self.concept(x))()
 def network(self):
  ls=[]
  for i,(xx,n) in enumerate(zip([-4.5,-1.5,1.5,4.5],[3,4,4,2])):ls.append([Dot([xx,y,0],radius=.15,color=[B,G,P,N][i]) for y in np.linspace(-2,2,n)])
  e=VGroup(*[Line(a.get_center(),b.get_center(),color="#42516D",stroke_width=1.5) for l,r in zip(ls[:-1],ls[1:]) for a in l for b in r]);d=VGroup(*[z for layer in ls for z in layer]);self.play(Create(e),run_time=.8);self.play(LaggedStart(*[GrowFromCenter(z) for z in d],lag_ratio=.04),run_time=1);return VGroup(e,d)
 def graph(self):
  p=[(-3,-1,0),(-1,1.4,0),(1,-1.2,0),(3,1.2,0),(0,.2,0)];e=[(0,1),(0,2),(1,2),(1,4),(2,4),(4,3),(2,3)]
  l=VGroup(*[Line(p[a],p[b],color="#52627E",stroke_width=3) for a,b in e]);d=VGroup(*[Dot(q,radius=.22,color=[B,G,P,N][i%4]) for i,q in enumerate(p)]);self.play(Create(l),run_time=.8);self.play(LaggedStart(*[GrowFromCenter(z) for z in d],lag_ratio=.1),run_time=.8);return VGroup(l,d)
 def vectors(self):
  ax=Axes(x_range=[-4,4,1],y_range=[-2.5,2.5,1],x_length=9,y_length=5,axis_config={"color":"#52627E"});ar=VGroup()
  for x in np.arange(-3,3.1,1):
   for y in np.arange(-1.5,1.6,.75):
    v=np.array([.35*np.cos(y),.35*np.sin(x),0]);ar.add(Arrow(ax.c2p(x,y),ax.c2p(x,y)+v,buff=0,color=B,stroke_width=2))
  hero=Arrow(ax.c2p(-2,-1),ax.c2p(1.2,1.5),buff=0,color=G,stroke_width=6);self.play(Create(ax),LaggedStart(*[GrowArrow(a) for a in ar],lag_ratio=.01),run_time=1.8);self.play(GrowArrow(hero));return VGroup(ax,ar,hero)
 def matrix(self):
  g=VGroup()
  for r,row in enumerate([["1","0","2"],["-1","3","1"],["2","1","0"]]):
   for c,val in enumerate(row):
    b=RoundedRectangle(width=1,height=.8,corner_radius=.1,stroke_color="#52627E",fill_color="#17243A",fill_opacity=1).move_to([c*1.15-1.15,1-r*.9,0]);g.add(VGroup(b,t(val,30,[B,G,P][(r+c)%3]).move_to(b)))
  self.play(LaggedStart(*[FadeIn(z,scale=.7) for z in g],lag_ratio=.1),run_time=1.4);return g
 def timeline(self):
  line=Line(LEFT*4.8,RIGHT*4.8,color="#52627E",stroke_width=5);g=VGroup()
  for i,x in enumerate([-3.8,-1.25,1.25,3.8]):
   d=Dot([x,0,0],radius=.18,color=[B,G,P,N][i]);g.add(VGroup(d,t(["INPUT","TRANSFORM","DECIDE","OUTPUT"][i],20).next_to(d,DOWN,buff=.3)))
  self.play(Create(line),LaggedStart(*[FadeIn(z,shift=UP*.2) for z in g],lag_ratio=.3),run_time=1.5);return VGroup(line,g)
 def equation(self,x):
  g=VGroup(*[t(w,31,[B,G,P,N][i]).move_to([0,1.1-i*.8,0]) for i,w in enumerate((x.get("key_points") or ["Input","Rule","Result"])[:4])]);self.play(LaggedStart(*[Write(z) for z in g],lag_ratio=.3),run_time=1.5);return g
 def compare(self,x):
  a=RoundedRectangle(width=4.4,height=2.8,corner_radius=.2,stroke_color=B,fill_color="#14243A",fill_opacity=1).shift(LEFT*2.4);b=RoundedRectangle(width=4.4,height=2.8,corner_radius=.2,stroke_color=G,fill_color="#2B2430",fill_opacity=1).shift(RIGHT*2.4);p=x.get("key_points") or ["Old model","New model"];g=VGroup(a,b,t("BEFORE",25,B).move_to(a.get_center()+UP*.5),t("AFTER",25,G).move_to(b.get_center()+UP*.5),t(p[0],20).move_to(a),t(p[-1],20).move_to(b));self.play(FadeIn(g),run_time=1.2);return g
 def flow(self):
  boxes=VGroup()
  for i,n in enumerate(["OBSERVE","REASON","ACT","LEARN"]):
   b=RoundedRectangle(width=1.9,height=.95,corner_radius=.15,stroke_color=[B,G,P,N][i],fill_color="#17243A",fill_opacity=1).move_to([-3.75+i*2.5,0,0]);b.add(t(n,18).move_to(b));boxes.add(b)
  ar=VGroup(*[Arrow(boxes[i].get_right(),boxes[i+1].get_left(),buff=.08) for i in range(3)]);self.play(LaggedStart(*[FadeIn(b,shift=UP*.2) for b in boxes],lag_ratio=.2),Create(ar),run_time=1.5);return VGroup(boxes,ar)
 def concept(self,x):
  core=Circle(radius=.8,color=G,fill_color="#332C24",fill_opacity=1);core.add(t("CORE",22,G).move_to(core));g=VGroup(core);sp=VGroup()
  for i,w in enumerate((x.get("key_points") or ["Idea","Mechanism","Outcome","Trade-off"])[:4]):
   a=PI/2-i*PI/2;p=np.array([2.7*np.cos(a),1.6*np.sin(a),0]);sp.add(Line(ORIGIN,p,color="#52627E"));d=Circle(radius=.52,color=[B,P,N,G][i],fill_color="#17243A",fill_opacity=1).move_to(p);d.add(t(w,15).move_to(d));g.add(d)
  self.play(Create(sp),FadeIn(g),run_time=1.5);return VGroup(sp,g)
