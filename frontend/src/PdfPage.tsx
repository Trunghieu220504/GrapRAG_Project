import {useEffect,useRef,useState} from 'react';
import * as pdfjs from 'pdfjs-dist';
import worker from 'pdfjs-dist/build/pdf.worker.min.mjs?url';
pdfjs.GlobalWorkerOptions.workerSrc=worker;
export default function PdfPage({url,page}:{url:string;page:number}){
 const canvas=useRef<HTMLCanvasElement>(null);const [error,setError]=useState('');
 useEffect(()=>{let stopped=false;const task=pdfjs.getDocument({url});setError('');
  void (async()=>{try{const doc=await task.promise;const pdfpage=await doc.getPage(page);if(stopped||!canvas.current)return;
    const viewport=pdfpage.getViewport({scale:1.1}),context=canvas.current.getContext('2d');if(!context)return;
    canvas.current.width=viewport.width;canvas.current.height=viewport.height;
    await pdfpage.render({canvasContext:context,viewport,canvas:canvas.current}).promise;
  }catch(e){if(!stopped)setError(String(e));}})();return()=>{stopped=true;void task.destroy();};},[url,page]);
 return error?<p className="error">{error}</p>:<canvas ref={canvas} className="pdf-page" aria-label={'Trang PDF '+page}/>;
}
