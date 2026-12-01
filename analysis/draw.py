from pathlib import Path
import json,shutil
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator
here=Path(__file__).resolve().parent;out=here/'regenerated';out.mkdir(exist_ok=True)
d=json.loads((out/'summary.json').read_text());ks=[2,4,6,8,10,12];ns=[20,40,60,80,100,120]
plt.rcParams.update({'font.family':'STIXGeneral','font.size':6.5,'axes.labelsize':6.5,'xtick.labelsize':6,'ytick.labelsize':6,'axes.linewidth':.7,'pdf.fonttype':42,'svg.fonttype':'none','axes.spines.top':True,'axes.spines.right':True,'axes.spines.left':True,'axes.spines.bottom':True})
plots=[('efficiency-path','path','k',ks,'mean_complete_ms',1000,'Intermediaries','Mean completion time (s)'),('efficiency-batch','batch','n',ns,'total_complete_ms',1000,'Payments','Cumulative completion time (s)'),('communication-path','path','k',ks,'mean_bytes',1000,'Intermediaries','Per-payment data (kB)'),('communication-batch','batch','n',ns,'total_bytes',1e6,'Payments','Total data (MB)')]
for filename,group,key,xs,metric,scale,xlabel,ylabel in plots:
 fig,ax=plt.subplots(figsize=(1.68,1.45));fig.subplots_adjust(left=.24,right=.97,bottom=.24,top=.97)
 for p,label,color,marker,ls in [('unlink-bp++','UnlinkPCN','#1F77B4','o','-'),('amhl-ecdsa','AMHL-ECDSA','#D97732','s','--')]:
  yy=[next(r[metric]/scale for r in d[group] if r['protocol']==p and r[key]==x) for x in xs]
  ax.plot(xs,yy,label=label,color=color,marker=marker,linestyle=ls,linewidth=.85,markersize=2.5,markerfacecolor='white',markeredgewidth=.65)
 ax.set(xlabel=xlabel,ylabel=ylabel,xticks=xs);ax.set_ylim(bottom=0);ax.margins(x=.055,y=.13);ax.yaxis.set_major_locator(MaxNLocator(nbins=4));ax.grid(color='#D9DDE2',linestyle=':',linewidth=.55);ax.set_axisbelow(True);ax.tick_params(direction='in',top=False,right=False,length=2,width=.5);ax.legend(loc='upper left',frameon=True,facecolor='white',edgecolor='#D5D5D5',framealpha=.95,fontsize=5.4,handlelength=1.3,borderpad=.3)
 if filename=='efficiency-batch':ax.yaxis.label.set_size(5.8)
 for sp in ax.spines.values():sp.set_visible(True)
 for ext in ['pdf','png','svg']:fig.savefig(out/f'{filename}.{ext}',dpi=400)
 plt.close(fig)
shutil.copy2(__file__,out/'draw-separate.py')
