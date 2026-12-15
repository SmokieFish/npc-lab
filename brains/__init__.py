from .simple import RandomBrain, FSMBrain
from .utility import UtilityBrain
from .keyword_rules import KeywordBrain


def make(name, model='qwen3.5:4b', seed=0):
    """按名字建大脑。LLM 相关的大脑延迟导入，纯编程实验不需要 Ollama。"""
    if name == 'random':
        return RandomBrain(seed)
    if name == 'fsm':
        return FSMBrain()
    if name == 'utility':
        return UtilityBrain()
    if name == 'keyword':
        return KeywordBrain()
    from llm import LLM
    if name in ('hybrid', 'spread'):          # spread = 混合 + 学到新规则后主动转告别人
        from .hybrid import HybridBrain
        return HybridBrain(LLM(model), spread=name == 'spread')
    if name.startswith('full'):               # 如 full、full+plain、full+think+commit
        from .full_llm import FullLLMBrain
        return FullLLMBrain(LLM(model), menu='plain' if 'plain' in name else 'described',
                            think='think' in name, commit='commit' in name)
    raise ValueError(name)
