// Übersetzt Englisch nach Deutsch, ganz im Browser: mit Bergamot, der Technik
// hinter der Übersetzung in Firefox.
import glue from '@browsermt/bergamot-translator/worker/bergamot-translator-worker.js?url';
import wasm from '@browsermt/bergamot-translator/worker/bergamot-translator-worker.wasm?url';

const FALLBACKS = {
  int8_prepare_a: 'int8PrepareAFallback',
  int8_prepare_b: 'int8PrepareBFallback',
  int8_prepare_b_from_transposed: 'int8PrepareBFromTransposedFallback',
  int8_prepare_b_from_quantized_transposed: 'int8PrepareBFromQuantizedTransposedFallback',
  int8_prepare_bias: 'int8PrepareBiasFallback',
  int8_multiply_and_add_bias: 'int8MultiplyAndAddBiasFallback',
  int8_select_columns_of_b: 'int8SelectColumnsOfBFallback',
};
const CONFIG = `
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
`;

async function download(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error((await response.json().catch(() => null))?.detail ?? '');
  return response.arrayBuffer();
}

async function start() {
  const [program, model, shortlist, vocab] = await Promise.all([
    download(wasm), ...['model', 'shortlist', 'vocab'].map((name) => download(`/api/admin/translator/${name}`)),
  ]);
  const Module = await new Promise((resolve, reject) => {
    self.Module = {
      instantiateWasm(imports, accept) {
        const gemm = Object.fromEntries(Object.entries(FALLBACKS).map(([key, name]) => [key, (...args) => self.Module.asm[name](...args)]));
        WebAssembly.instantiate(program, { ...imports, wasm_gemm: gemm }).then(({ instance }) => accept(instance), reject);
        return {};
      },
      onRuntimeInitialized: () => resolve(self.Module),
    };
    importScripts(glue);
  });
  const memory = (buffer, alignment) => {
    const aligned = new Module.AlignedMemory(buffer.byteLength, alignment);
    aligned.getByteArrayView().set(new Int8Array(buffer));
    return aligned;
  };
  const vocabs = new Module.AlignedMemoryList();
  vocabs.push_back(memory(vocab, 64));
  const loaded = new Module.TranslationModel(CONFIG, memory(model, 256), memory(shortlist, 64), vocabs, null);
  const service = new Module.BlockingService({ cacheSize: 0 });
  return (texts) => {
    const input = new Module.VectorString();
    const options = new Module.VectorResponseOptions();
    for (const text of texts) {
      input.push_back(text);
      options.push_back({ alignment: false, html: false, qualityScores: false });
    }
    const result = service.translate(loaded, input, options);
    const output = texts.map((_, i) => result.get(i).getTranslatedText());
    for (const used of [input, options, result]) used.delete();
    return output;
  };
}

let ready;
self.onmessage = async ({ data: { id, texts } }) => {
  try {
    ready ??= start();
    self.postMessage({ id, texts: (await ready)(texts) });
  } catch (error) {
    ready = null;
    self.postMessage({ id, error: error.message });
  }
};
