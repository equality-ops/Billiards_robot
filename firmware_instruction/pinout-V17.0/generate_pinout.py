from pathlib import Path
import sys, csv, re, hashlib, json
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
import pypdfium2 as pdfium
sys.stdout.reconfigure(encoding='utf-8')
R=Path(r'D:\Users\billiards_robot'); O=R/'firmware_instruction/pinout-V17.0'
B=R/'firmware-V17.0/source/ports/stm32/boards/WEACTSTUDIO_MINI_STM32H743'
pdfmetrics.registerFont(TTFont('CN',r'C:\Windows\Fonts\msyh.ttc',subfontIndex=0))
pdfmetrics.registerFont(TTFont('CNBold',r'C:\Windows\Fonts\msyhbd.ttc',subfontIndex=0))
# Explicit rows keep the exported CSV and printed table identical.
left=[
 ('电机 0\nTIM4_CH3',[('PWM','PD14'),('DIR','PD15')]),
 ('电机 1\nTIM15_CH1',[('PWM','PE5'),('DIR','PE6')]),
 ('电机 2\nTIM16_CH1',[('PWM','PB8'),('DIR','PD3')]),
 ('电机 3\nTIM17_CH1',[('PWM','PB9'),('DIR','PD5')]),
 ('姿态传感器\nSPI2',[('SCK','PB13'),('MOSI','PB15'),('MISO','PB14'),('CS · 660','PB12'),('CS · 963','PE4')]),
 ('ToF / TCA\nI2C2 [2]',[('SCL','PB10'),('SDA','PB11'),('XSHUT','未分配'),('INT','未分配')]),
 ('扩展 SPI4\n[3]',[('SCK','PE12'),('MOSI','PE14'),('MISO','PE13'),('NSS / CS','PE4')]),
 ('通用 I2C1\n[4]',[('SCL','PB8'),('SDA','PB9')]),
 ('通用 PWM\nTIM4 [4]',[('PWM0 / CH3','PD14'),('PWM1 / CH4','PD15')]),
 ('通用 UART4',[('TX','PD1'),('RX','PD0')]),
 ('通用 UART8',[('TX','PE1'),('RX','PE0')]),
]
right=[
 ('编码器 0\nTIM2',[('A','PA0'),('B','PA1')]),
 ('编码器 1\nTIM3',[('A','PA6'),('B','PA7')]),
 ('编码器 2\nTIM8 [1]',[('A','PC6'),('B','PC7')]),
 ('编码器 3\nTIM1',[('A','PE9'),('B','PE11')]),
 ('无线串口 0\nUART3',[('TX','PD8'),('RX','PD9')]),
 ('无线串口 1\nUART7',[('TX','PE8'),('RX','PE7')]),
 ('通用 UART2',[('TX','PA2'),('RX','PA3')]),
 ('通用 UART6\n[1]',[('TX','PC6'),('RX','PC7')]),
 ('外接按键\n低电平有效',[('KEY1','PC0'),('KEY2','PC1'),('KEY3','PC2'),('KEY4','PC3')]),
 ('板载按键',[('K1 · 高有效','PC13')]),
 ('板载 LED',[('LED_BLUE','PE3')]),
 ('模拟输入\n[5]',[('ADC0','PC0'),('ADC1','PC1'),('ADC2','PC2'),('ADC3','PC3'),('ADC4','PC4'),('ADC5','PC5')]),
 ('通用 UART1\n[6]',[('TX','PA9'),('RX','PA10')]),
 ('通用 UART5\n[3]',[('TX','PB13'),('RX','PB12')]),
]
# Validate the table against source declarations, not an inferred pin-mux list.
config=(B/'mpconfigboard.h').read_text()
for side in [left,right]:
 for group, rows in side:
  uart=re.search(r'UART(\d)',group)
  if uart:
   for function,pin in rows:
    macro=f'MICROPY_HW_UART{uart[1]}_{function}'
    assert re.search(r'#define\s+'+macro+r'\s+\(pin_'+pin[1:]+r'\)',config),(group,function,pin)
  if group.startswith(('通用 I2C1','ToF / TCA')):
   bus=1 if 'I2C1' in group else 2
   for function,pin in rows:
    if pin!='未分配': assert re.search(r'#define\s+MICROPY_HW_I2C'+str(bus)+'_'+function+r'\s+\(pin_'+pin[1:]+r'\)',config)
extra=(B/'usermods/smartcar/smartcar_extra.c').read_text()
assert '{pin_D14, pin_E5, pin_B8, pin_B9}' in extra
assert '{pin_D15, pin_E6, pin_D3, pin_D5}' in extra
assert '{pin_C0, pin_C1, pin_C2, pin_C3}' in extra
aliases=dict(line.split(',') for line in (B/'pins.csv').read_text().splitlines() if ',' in line)
for group,rows in left+right:
 for function,pin in rows:
  if pin!='未分配': assert pin in aliases.values(),(group,pin)
for i in range(6): assert aliases[f'ADC{i}']==f'PC{i}'
W,H=A4; M=27; gap=18; TW=(W-2*M-gap)/2; TOP=748; HEADER=25; BODY=510
pdf=O/'STM32H743_V17.0_引脚分配表.pdf'
c=canvas.Canvas(str(pdf),pagesize=A4,pageCompression=1)
c.setTitle('STM32H743 V17.0 固件引脚分配表');c.setAuthor('Billiards Robot Project')
ink=colors.HexColor('#343434'); grid=colors.HexColor('#999999'); muted=colors.HexColor('#686868')
def text(txt,x,y,size=10,font='CN',align='left',color=ink):
 c.setFillColor(color);c.setFont(font,size)
 if align=='center':c.drawCentredString(x,y,txt)
 elif align=='right':c.drawRightString(x,y,txt)
 else:c.drawString(x,y,txt)
def fit(txt,size,maxw,font='CN'):
 while pdfmetrics.stringWidth(txt,font,size)>maxw:size-=.2
 return size
def draw_table(x,groups):
 widths=[83,94,TW-177];edges=[x,x+widths[0],x+sum(widths[:2]),x+TW]
 total=sum(len(rows) for _,rows in groups);rh=BODY/total;bottom=TOP-HEADER-BODY
 c.setFillColor(colors.HexColor('#f2f2f2'));c.rect(x,TOP-HEADER,TW,HEADER,fill=1,stroke=0)
 c.setStrokeColor(grid);c.setLineWidth(1.8);c.rect(x,bottom,TW,HEADER+BODY,fill=0,stroke=1)
 for edge in edges[1:3]:c.line(edge,bottom,edge,TOP)
 c.line(x,TOP-HEADER,x+TW,TOP-HEADER)
 for j,head in enumerate(['外设','功能','对应引脚']):
  text(head,(edges[j]+edges[j+1])/2,TOP-17,12,'CNBold','center')
 y=TOP-HEADER
 for group,rows in groups:
  height=len(rows)*rh;label=group.split('\n');fs=10 if len(rows)>1 else 9.3;step=13
  for n,line in enumerate(label):
   font='CN' if n else 'CNBold';size=fit(line,fs if n==0 else 8.6,widths[0]-7,font)
   text(line,x+widths[0]/2,y-height/2+(len(label)-1)*step/2-n*step-3.5,size,font,'center')
  for j,(fun,pin) in enumerate(rows):
   yy=y-(j+.5)*rh-3.5
   text(fun,edges[1]+7,yy,fit(fun,10,widths[1]-12))
   text(pin,edges[2]+9,yy,10.9 if pin!='未分配' else 9.4)
  y-=height
  if y>bottom+.01:c.line(x,y,x+TW,y)
 return bottom
text('STM32H743 固件引脚分配表',M,H-38,22,'CNBold')
text('V17.0',W-M,H-38,15,'CNBold','right')
text('WEACTSTUDIO_MINI_STM32H743  /  STM32H743VIT6',M,H-58,10,color=muted)
text('默认分配与板级接口 · 按 MCU 引脚命名（PA0 对应 MicroPython "A0"）',M,H-76,9.2,color=muted)
draw_table(M,left);draw_table(M+TW+gap,right)
y=TOP-HEADER-BODY-18
text('接线说明与资源共用',M,y,10.2,'CNBold');y-=16
notes=[
 '[1] 编码器 2 与 UART6 共用 PC6/PC7，固件禁止同时初始化。',
 '[2] ToF：单颗直连用 direct=True；默认经 TCA CH0。XSHUT/INT 无固件分配。',
 '     I2C2 不可由 DL1X 与独立 machine.I2C(2) 并发访问；模块共地，信号兼容 3.3V。',
 '[3] IMU 与 UART5 共用引脚；IMU963 的 CS 与 SPI4 NSS 共用 PE4。',
 '[4] I2C1 与电机 2/3 共用 PB8/PB9；通用 PWM0/1 与电机 0 共用 TIM4。',
 '[5] ADC0..3 与外接按键共用 PC0..3；另可用 ADC 引脚：PA0..7、PB0/PB1。',
 '[6] UART1 的 PA9/PA10 另有 USB VBUS/ID 板级别名，使用前检查连接。',
]
for note in notes:
 text(note,M,y,8.7);y-=13
text('ticker 0/1/2/3：TIM12 / TIM13 / TIM14 / TIM6；TIM7 空闲；不固定占用 GPIO。',M,y-3,8.7);y-=19
text('屏幕专用线、拨码开关、电池分压、蜂鸣器、舵机：当前固件未定义固定接线。',M,y,8.7);y-=15
text('保留资源：USB PA11/PA12，SWD PA13/PA14；板载 Flash/QSPI 与 microSD 引脚勿占用。',M,y,8.7)
c.setStrokeColor(grid);c.setLineWidth(.5);c.line(M,31,W-M,31)
text('依据 V17.0 源码及 PIN_ASSIGNMENT；引脚复用以实际启用功能为准。',M,19,7.4,color=muted)
text('2026-11-09',W-M,19,7.4,align='right',color=muted)
c.save()
# A4 at 300 dpi; lossless high-resolution image for insertion and printing.
p=pdfium.PdfDocument(str(pdf)); page=p[0]; im=page.render(scale=300/72).to_pil()
png=pdf.with_suffix('.png');im.save(png,dpi=(300,300))
with (O/'STM32H743_V17.0_引脚分配表.csv').open('w',encoding='utf-8-sig',newline='') as f:
 writer=csv.writer(f);writer.writerow(['外设','功能','对应引脚'])
 for group,rows in left+right:
  for function,pin in rows:writer.writerow([group.replace('\n',' / '),function,pin])
(O/'接线说明.txt').write_text('STM32H743 V17.0 固件引脚分配表\n生成日期：2026-11-09\n依据：firmware-V17.0/PIN_ASSIGNMENT.txt、板级 mpconfigboard.h/pins.csv/machine_board.c 和 smartcar 驱动。\nWSL 活动源码 25 文件与 V17 快照一致。表中的 UART/SPI/I2C/ADC 为默认映射，不代表全部同时启用。\n\n'+'\n'.join(notes)+'\n\n电机0..3依次为TIM4_CH3/TIM15_CH1/TIM16_CH1/TIM17_CH1，控制模式是PWM+DIR。\n编码器0..3依次为TIM2/TIM3/TIM8/TIM1，A/B两相。\n本表只描述固件接线配置，未进行硬件测试。\n',encoding='utf-8')
print(json.dumps({'pdf':str(pdf),'png':str(png),'size':im.size,'left_rows':sum(len(r) for _,r in left),'right_rows':sum(len(r) for _,r in right),'bottom_note_y':y},ensure_ascii=False))
