from pathlib import Path
import re,html,sys,hashlib,json
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle,PageBreak,CondPageBreak,KeepTogether
sys.stdout.reconfigure(encoding='utf-8')
R=Path(r'D:\Users\billiards_robot'); D=R/'firmware_instruction'; TMP=R/'tmp/manual-v17'
p=D/'STM32H743_MicroPython_固件接口说明.md'; out=p.with_suffix('.pdf')
pdfmetrics.registerFont(TTFont('CN',r'C:\Windows\Fonts\simsun.ttc',subfontIndex=0))
pdfmetrics.registerFont(TTFont('LatinMono',r'C:\Windows\Fonts\consola.ttf'))
pdfmetrics.registerFontFamily('CN',normal='CN',bold='CN',italic='CN',boldItalic='CN')
W,H=A4; margin=43; width=W-2*margin
base=ParagraphStyle('body',fontName='CN',fontSize=10,leading=15.3,spaceAfter=6,wordWrap='CJK',textColor=colors.HexColor('#18222d'))
styles={
 'body':base,
 'quote':ParagraphStyle('quote',parent=base,fontSize=9.4,leading=14,textColor=colors.HexColor('#435568')),
 'h1':ParagraphStyle('h1',parent=base,fontSize=23,leading=31,spaceAfter=20,keepWithNext=True),
 'h2':ParagraphStyle('h2',parent=base,fontSize=17,leading=23,spaceBefore=5,spaceAfter=14,keepWithNext=True),
 'h3':ParagraphStyle('h3',parent=base,fontSize=12.7,leading=19,spaceBefore=12,spaceAfter=8,keepWithNext=True),
 'h4':ParagraphStyle('h4',parent=base,fontSize=11,leading=17,spaceBefore=9,spaceAfter=5,keepWithNext=True),
 'cell':ParagraphStyle('cell',parent=base,fontSize=8.8,leading=13,spaceAfter=0),
 'headcell':ParagraphStyle('headcell',parent=base,fontSize=9,leading=13,spaceAfter=0,textColor=colors.white),
 'code':ParagraphStyle('code',parent=base,fontSize=8.4,leading=11.5,spaceAfter=0,leftIndent=7,rightIndent=7,wordWrap='CJK'),
}
def inline(s):
 s=html.escape(s)
 s=re.sub(r'`([^`]+)`',lambda m:'<font color="#16465c">'+m.group(1)+'</font>',s)
 s=re.sub(r'\*\*([^*]+)\*\*',r'<b>\1</b>',s)
 s=re.sub(r'\[([^\]]+)\]\([^)]+\)',r'\1',s)
 return s
story=[]; chapter=[]
def para(s,kind='body'): return Paragraph(inline(s),styles[kind])
def code_lines(lines):
 result=[]
 for raw in lines:
  # Width-aware wrap preserving full text; no character gets truncated.
  parts=[]; curr=''; used=0
  for c in raw.expandtabs(4):
   font='LatinMono' if ord(c)<128 else 'CN'
   cw=pdfmetrics.stringWidth(c,font,8.4)
   if used+cw>width-25:
    parts.append(curr); curr='    '; used=pdfmetrics.stringWidth(curr,'LatinMono',8.4)
   curr+=c; used+=cw
  parts.append(curr)
  for part in parts:
   chunks=[]
   for seg in re.findall(r'[\x00-\x7f]+|[^\x00-\x7f]+',part):
    font='LatinMono' if ord(seg[0])<128 else 'CN'
    chunks.append('<font name="'+font+'">'+html.escape(seg).replace(' ','&#160;')+'</font>')
   result.append(Paragraph(''.join(chunks) or '&#160;',styles['code']))
 return result
lines=p.read_text(encoding='utf-8').splitlines(); i=0
while i<len(lines):
 line=lines[i]; st=line.strip()
 if not st or st=='---': i+=1; continue
 if st.startswith('```'):
  i+=1; content=[]
  while i<len(lines) and not lines[i].startswith('```'):
   content.append(lines[i]);i+=1
  flow=code_lines(content)
  story.append(CondPageBreak(50)); story.append(Spacer(1,4))
  if len(flow)<=19: story.append(KeepTogether(flow))
  else: story.extend(flow)
  story.append(Spacer(1,9));i+=1;continue
 if st.startswith('|'):
  rows=[]
  while i<len(lines) and lines[i].strip().startswith('|'):
   row=[x.strip() for x in lines[i].strip().strip('|').split('|')]
   if not all(re.fullmatch(r':?-+:?',x or ' ') for x in row): rows.append(row)
   i+=1
  n=max(map(len,rows)); ratios={2:[0.34,0.66],3:[0.22,0.20,0.58],4:[0.23,0.25,0.25,0.27]}.get(n,[1/n]*n)
  if n==3 and rows[0][0]=='顺序': ratios=[0.08,0.43,0.49]
  if n==3 and rows[0][0]=='参数': ratios=[0.26,0.15,0.59]
  cells=[[para(x,'headcell' if j==0 else 'cell') for x in row+['']*(n-len(row))] for j,row in enumerate(rows)]
  table=Table(cells,colWidths=[width*x for x in ratios],repeatRows=1,hAlign='LEFT')
  table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#284a60')),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),7),('RIGHTPADDING',(0,0),(-1,-1),7),('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6),('LINEBELOW',(0,0),(-1,0),0.6,colors.HexColor('#284a60')),('LINEBELOW',(0,1),(-1,-1),0.3,colors.HexColor('#ccd5db')),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#f3f6f8')])]))
  story.append(table);story.append(Spacer(1,10));continue
 m=re.match(r'^(#{1,4})\s+(.*)',st)
 if m:
  level=len(m[1]);text=m[2]
  if level==2:
   story.append(CondPageBreak(160)); story.append(Spacer(1,15))
  story.append(para(text,'h'+str(level)));i+=1;continue
 if st.startswith('>'):
  text=st.lstrip('>').strip()
  if text: story.append(para(text,'quote'))
  i+=1;continue
 if re.match(r'^([-*]|\d+\.)\s+',st):
  story.append(para(st));i+=1;continue
 parts=[st];i+=1
 while i<len(lines) and lines[i].strip() and not re.match(r'^(#|\||>|```|---|[-*] |\d+\. )',lines[i].strip()):
  parts.append(lines[i].strip());i+=1
 story.append(para(' '.join(parts)))
class Doc(SimpleDocTemplate):
 def afterFlowable(self,f):
  if isinstance(f,Paragraph) and f.style.name in ('h2','h3'):
   text=f.getPlainText(); key='sec-'+str(len(chapter)); self.canv.bookmarkPage(key)
   self.canv.addOutlineEntry(text,key,0 if f.style.name=='h2' else 1,False)
   chapter.append((self.page,text))
def frame(canvas,doc):
 canvas.saveState();canvas.setFont('CN',8.2);canvas.setFillColor(colors.HexColor('#607182'))
 canvas.drawString(margin,H-26,'STM32H743 MicroPython  |  V17.0 固件接口说明')
 canvas.setStrokeColor(colors.HexColor('#d8dfe5'));canvas.line(margin,H-32,W-margin,H-32)
 canvas.drawString(margin,24,'2026-10-17  ·  硬件验证状态见第 9 章')
 canvas.drawRightString(W-margin,24,str(doc.page));canvas.restoreState()
doc=Doc(str(out),pagesize=A4,leftMargin=margin,rightMargin=margin,topMargin=46,bottomMargin=43,title='STM32H743 MicroPython 固件接口说明 V17.0',author='Billiards Robot Project')
doc.build(story,onFirstPage=frame,onLaterPages=frame)
(TMP/'pdf_sections.json').write_text(json.dumps(chapter,ensure_ascii=False,indent=2),encoding='utf-8')
print('PDF:',out,'bytes:',out.stat().st_size)
# Render every page and contact sheets for visual QA.
import pypdfium2 as pdfium
from PIL import Image,ImageOps,ImageDraw
pdf=pdfium.PdfDocument(str(out)); thumbs=[]
for idx in range(len(pdf)):
 page=pdf[idx];img=page.render(scale=1.25).to_pil(); img.save(TMP/f'page-{idx+1:02}.png')
 img.thumbnail((238,337)); tile=Image.new('RGB',(258,365),'#dddddd');tile.paste(img,((258-img.width)//2,5));ImageDraw.Draw(tile).text((10,345),str(idx+1),fill='black');thumbs.append(tile)
for start in range(0,len(thumbs),12):
 batch=thumbs[start:start+12]; sheet=Image.new('RGB',(258*4,365*3),'white')
 for j,img in enumerate(batch):sheet.paste(img,((j%4)*258,(j//4)*365))
 sheet.save(TMP/f'contact-{start//12+1}.png')
print('Pages:',len(pdf));print('Rendered all pages and contact sheets.')
