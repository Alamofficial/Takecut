using System;
using System.IO;
class Frames {
  static int width=20;
  static float[] Compare(float[] x,float[] y) {
    int nx=Math.Min(124,x.Length/width),ny=Math.Min(124,y.Length/width);
    var result=new float[8];
    var prev=new float[ny+1];var cur=new float[ny+1];
    var dist=new float[ny+1];
    for(int j=0;j<=ny;j++)prev[j]=(j<6?.19f:.62f)*j;
    int[] ends={Math.Min(13,nx),Math.Min(23,nx),Math.Min(39,nx),Math.Min(64,nx),nx};
    for(int i=1;i<=nx;i++){
      cur[0]=(i<6?.19f:.62f)*i;
      float best=999;int bj=0;
      int start=Math.Max(1,i-10-i/3),stop=Math.Min(ny,i+10+i/3);
      if(start>stop){for(int k=0;k<5;k++)if(ends[k]>=i)result[k]=1;result[5]=1;return result;} if(start>1)cur[start-1]=999;
      if(stop<ny)cur[stop+1]=999; if(stop+1<ny)cur[stop+2]=999;
      for(int j=start;j<=stop;j++){
        int a=(i-1)*width,b=(j-1)*width;float dot=0;
        for(int k=0;k<width;k++)dot+=x[a+k]*y[b+k];
        float d=Math.Min(1.4f,1-dot);
        float s=Math.Min(prev[j-1]+d,Math.Min(prev[j],cur[j-1])+.10f+.72f*d);
        cur[j]=s;
        if(j*2>=i && s<best){best=s;bj=j;}
      }
      for(int k=0;k<ends.Length;k++)if(i==ends[k])result[k]=Math.Min(1,best/i);
      if(i==nx){result[5]=Math.Min(1,cur[ny]/Math.Max(nx,ny));result[6]=bj;}
      if(i<ny && i==nx)result[7]=best/i;
      var tmp=prev;prev=cur;cur=tmp;
    }
    return result;
  }
  static void Main(string[] arg) {
    using(var r=new BinaryReader(File.OpenRead(arg[0])))
    using(var w=new BinaryWriter(File.Create(arg[1]))){
      int count=r.ReadInt32();var data=new float[count][];
      for(int i=0;i<count;i++){
         int n=r.ReadInt32();var z=r.ReadBytes(n*4);data[i]=new float[n];Buffer.BlockCopy(z,0,data[i],0,n*4);
      }
      // Compute a bounded batch in parallel, then preserve the order of pairs on disk.
      while(r.BaseStream.Position<r.BaseStream.Length){
        int n=(int)Math.Min(4096,(r.BaseStream.Length-r.BaseStream.Position)/8);
        if(n==0)throw new InvalidDataException();
        var left=new int[n];var right=new int[n];var result=new float[n][];
        for(int i=0;i<n;i++){left[i]=r.ReadInt32();right[i]=r.ReadInt32();}
        System.Threading.Tasks.Parallel.For(0,n, new System.Threading.Tasks.ParallelOptions{
          MaxDegreeOfParallelism=Math.Min(10,Math.Max(1,Environment.ProcessorCount-1))
        }, i=>{result[i]=Compare(data[left[i]],data[right[i]]);});
        foreach(var row in result)foreach(var d in row)w.Write(d);
      }
    }
  }
}
