"""本地 Ollama 调用：关闭思考、用 JSON schema 约束输出、缓存相同请求、统计调用量。

沿用小遥项目的经验：Ollama 的 /v1 兼容接口不认 think=False，这里直接用原生 /api/chat。

环境变量：
  OLLAMA_URL      Ollama 地址，默认 http://localhost:11434，可指向另开的并行实例
  NPC_LLM_CACHE   可选，磁盘缓存文件路径。设置后相同请求跨进程复用（重跑实验不再真的调用），
                  命中记在 disk_hits 里，不算进 calls。默认不开，这样「每局调用几次」的统计不受影响。
"""
import json
import os
import threading
import time
import urllib.error
import urllib.request

URL = os.environ.get('OLLAMA_URL', 'http://localhost:11434') + '/api/chat'


class LLM:
    def __init__(self, model='qwen3.5:4b', cache=True, max_tokens=200, retries=3, timeout=600):
        self.model, self.use_cache, self.max_tokens = model, cache, max_tokens
        self.retries, self.timeout = retries, timeout
        self.cache, self.lock = {}, threading.Lock()
        self.disk_path, self.disk = os.environ.get('NPC_LLM_CACHE') if cache else None, {}
        if self.disk_path and os.path.exists(self.disk_path):
            with open(self.disk_path, encoding='utf-8') as f:
                self.disk = json.load(f)
        self.stats = {'calls': 0, 'cache_hits': 0, 'disk_hits': 0, 'prompt_tokens': 0, 'output_tokens': 0,
                      'llm_seconds': 0.0, 'bad_json': 0, 'retries': 0}

    def post(self, body):
        """发一次请求；连接失败或超时就退避重试，几次都不行才抛出。"""
        data = json.dumps(body).encode()
        for attempt in range(self.retries):
            try:
                req = urllib.request.Request(URL, data, {'Content-Type': 'application/json'})
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    return json.load(resp)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if attempt == self.retries - 1:
                    raise RuntimeError(f'连不上 Ollama（{URL}，模型 {self.model}）：{e}') from e
                with self.lock:
                    self.stats['retries'] += 1
                time.sleep(2 ** attempt)

    def warmup(self):
        """先发一个极短的请求把模型载入显存，免得第一局的耗时里混进几秒到几十秒的加载时间。不计入统计。"""
        self.post({'model': self.model, 'stream': False, 'think': False, 'keep_alive': '30m',
                   'options': {'num_predict': 1}, 'messages': [{'role': 'user', 'content': '你好'}]})

    def json(self, system, user, schema):
        key = json.dumps([system, user, schema], ensure_ascii=False)
        with self.lock:
            if self.use_cache and key in self.cache:
                self.stats['cache_hits'] += 1
                return self.cache[key]
            dkey = f'{self.model}\n{key}'
            if dkey in self.disk:
                self.stats['disk_hits'] += 1
                self.cache[key] = self.disk[dkey]
                return self.cache[key]
        body = {'model': self.model, 'stream': False, 'think': False, 'format': schema, 'keep_alive': '30m',
                'options': {'temperature': 0, 'seed': 0, 'num_predict': self.max_tokens},
                'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]}
        t0 = time.time()
        r = self.post(body)
        try:
            out = json.loads(r['message']['content'])
        except (json.JSONDecodeError, KeyError):
            out = None
        with self.lock:
            s = self.stats
            s['calls'] += 1
            s['prompt_tokens'] += r.get('prompt_eval_count', 0)
            s['output_tokens'] += r.get('eval_count', 0)
            s['llm_seconds'] += time.time() - t0
            s['bad_json'] += out is None
            if out is not None and self.use_cache:
                self.cache[key] = out
                if self.disk_path:
                    self.disk[dkey] = out
                    tmp = self.disk_path + '.tmp'
                    with open(tmp, 'w', encoding='utf-8') as f:
                        json.dump(self.disk, f, ensure_ascii=False)
                    os.replace(tmp, self.disk_path)
        return out
