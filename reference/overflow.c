// EASY backfill (true runtimes) with optional cloud overflow after a wait budget. Shares no code with sim.c.
#include <stdlib.h>
#include <string.h>
typedef struct {double end; int g;} Run;
// wait[] is filled in hours; cloud[] = 1 if the job overflowed. budget<0 disables overflow.
void replay(int n,const double*s,const double*d,const int*g,int cap,double budget,double prov,double*wait,int*cloud){
  Run r[256],u[256]; int nr=0,free_=cap,i=0,m=0; int*q=malloc((n+1)*sizeof(int));
  while(i<n||m){
    double t=1e300; if(i<n)t=s[i]; for(int k=0;k<nr;k++)if(r[k].end<t)t=r[k].end;
    if(budget>=0)for(int k=0;k<m;k++){double x=s[q[k]]+budget;if(x<t)t=x;if(k==0)break;}
    for(int k=0;k<nr;)if(r[k].end<=t){free_+=r[k].g;r[k]=r[--nr];}else k++;
    while(i<n&&s[i]<=t){cloud[i]=0;if(g[i]>cap){cloud[i]=1;wait[i]=prov;i++;}else q[m++]=i++;}
    int w=0,block=0,extra=0; double shadow=0;
    for(int k=0;k<m;k++){int j=q[k],go=0;
      if(!block){ if(g[j]<=free_)go=1; else {block=1; memcpy(u,r,nr*sizeof(Run)); int c=nr,av=free_; shadow=t;
          while(av<g[j]){int b=0;for(int a=1;a<c;a++)if(u[a].end<u[b].end)b=a; av+=u[b].g;shadow=u[b].end;u[b]=u[--c];} extra=av-g[j];} }
      else if(g[j]<=free_&&(t+d[j]<=shadow||g[j]<=extra)){go=1;if(t+d[j]>shadow)extra-=g[j];}
      if(go){wait[j]=t-s[j];free_-=g[j];r[nr].end=t+d[j];r[nr++].g=g[j];}
      else if(budget>=0&&t>=s[j]+budget-1e-9){wait[j]=t-s[j]+prov;cloud[j]=1;}
      else q[w++]=j;
      if(free_==0&&budget<0){while(++k<m)q[w++]=q[k];}
    } m=w;
  } free(q);
}
