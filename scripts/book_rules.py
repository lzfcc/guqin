"""Shared notation checks for book review and confidence scoring."""
import json
import re
from pathlib import Path


KNOWLEDGE = Path(__file__).resolve().parents[1] / 'data/knowledge'
RULES = json.loads((KNOWLEDGE / 'components.json').read_bytes())
WORDS = set(RULES['roles']['action']) | set(RULES['compound']) | {
    '歷', '至', '涓', '拂', '滚', '滾', '拶对', '蠲', '带', '長鎖', '长锁', '锁', '鎖',
    '散', '就', '绰', '綽', '注', '外', '半', '上', '下', '分', '徽', '间', '間', '待辨',
    '掐拂历', '掐撮三声', '掐撮', '潑剌', '虛起', '對过', '對過', '按對',
    *RULES['roles']['finger'], *'一二三四五六七八九十',
}
KNOWN = re.compile('(?:' + '|'.join(sorted(WORDS, key=len, reverse=True)) + ')++')
CHECKS = json.loads((KNOWLEDGE / 'sqmp-rules.json').read_bytes())
PATTERNS = {name: re.compile(rule['pattern']) for name, rule in CHECKS.items()}
HOOK = PATTERNS['勾打']


def risks(text):
    result = [name for name, rule in CHECKS.items() if rule.get('gate') and PATTERNS[name].search(text)]
    if not KNOWN.fullmatch(text):
        result.append('词表外')
    return result
