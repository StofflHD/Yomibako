(function(){let e={int8_prepare_a:`int8PrepareAFallback`,int8_prepare_b:`int8PrepareBFallback`,int8_prepare_b_from_transposed:`int8PrepareBFromTransposedFallback`,int8_prepare_b_from_quantized_transposed:`int8PrepareBFromQuantizedTransposedFallback`,int8_prepare_bias:`int8PrepareBiasFallback`,int8_multiply_and_add_bias:`int8MultiplyAndAddBiasFallback`,int8_select_columns_of_b:`int8SelectColumnsOfBFallback`};async function t(e){let t=await fetch(e);if(!t.ok)throw Error((await t.json().catch(()=>null))?.detail??``);return t.arrayBuffer()}async function n(){let[n,r,i,a]=await Promise.all([t(`/assets/bergamot-translator-worker-DrM__wQ3.wasm`),...[`model`,`shortlist`,`vocab`].map(e=>t(`/api/admin/translator/${e}`))]),o=await new Promise((t,r)=>{self.Module={instantiateWasm(t,i){let a=Object.fromEntries(Object.entries(e).map(([e,t])=>[e,(...e)=>self.Module.asm[t](...e)]));return WebAssembly.instantiate(n,{...t,wasm_gemm:a}).then(({instance:e})=>i(e),r),{}},onRuntimeInitialized:()=>t(self.Module)},importScripts(`/assets/bergamot-translator-worker-KyF9lJ3Z.js`)}),s=(e,t)=>{let n=new o.AlignedMemory(e.byteLength,t);return n.getByteArrayView().set(new Int8Array(e)),n},c=new o.AlignedMemoryList;c.push_back(s(a,64));let l=new o.TranslationModel(`
beam-size: 1
normalize: 1.0
word-penalty: 0
cpu-threads: 0
gemm-precision: int8shiftAlphaAll
skip-cost: true
alignment: soft
quiet: true
quiet-translation: true
max-length-break: 128
mini-batch-words: 1024
workspace: 128
max-length-factor: 2.0
`,s(r,256),s(i,64),c,null),u=new o.BlockingService({cacheSize:0});return e=>{let t=new o.VectorString,n=new o.VectorResponseOptions;for(let r of e)t.push_back(r),n.push_back({alignment:!1,html:!1,qualityScores:!1});let r=u.translate(l,t,n),i=e.map((e,t)=>r.get(t).getTranslatedText());for(let e of[t,n,r])e.delete();return i}}let r;self.onmessage=async({data:{id:e,texts:t}})=>{try{r??=n(),self.postMessage({id:e,texts:(await r)(t)})}catch(t){r=null,self.postMessage({id:e,error:t.message})}}})();