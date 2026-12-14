"""Measure style and flag places for review, without inferring authorship."""
import argparse
import re
from pathlib import Path

from analyze_style import measure, paragraphs, punctuation_dashes, sentences, write_report

MIN_WORDS = 300
LIMITS = {
    'sentence_mean': (15, 21), 'sentence_median': (14, 20),
    'sentence_p90': (24, 34), 'sentence_sd': (5, 10.5),
    'sentences_under_8_pct': (0, 10), 'sentences_over_40_pct': (0, 2),
}
TOLERANCES = {
    'sentence_mean': 3, 'sentence_median': 3,
    'sentence_p90': 5, 'commas_per_sentence': .6,
}


def compare(metrics, reference):
    if min(metrics['words'], reference['words']) < MIN_WORDS:
        return {'status': 'insufficient_data'}
    delta = {key: round(metrics[key] - reference[key], 2) for key in TOLERANCES}
    if not reference['sentence_sd']:
        return {'status': 'constant_reference', 'deltas': delta, 'sd_ratio': None}
    ratio = round(metrics['sentence_sd'] / reference['sentence_sd'], 3)
    return {
        'status': 'compared', 'deltas': delta, 'sd_ratio': ratio,
        'project_numeric_criteria_met': (
            all(abs(delta[key]) <= limit for key, limit in TOLERANCES.items())
            and .65 <= ratio <= 1.45
        ),
    }


def check(raw, reference=None):
    m = measure(raw, True)
    ref = measure(reference) if reference is not None else None
    signals = []
    prose = ' '.join(x['text'] for x in m.get('sentence_records', []))
    semicolon_text = re.sub(r'```.*?```', '', raw, flags=re.S)
    semicolon_text = re.sub(r'`[^`\n]*`', '', semicolon_text)
    m['semicolon_sentence_review_matches'] = [
        sentence for paragraph in paragraphs(semicolon_text)
        for sentence in sentences(paragraph) if ';' in sentence
    ]
    if m['semicolon_sentence_review_matches']:
        signals.append('Точка с запятой внутри предложения. Проверьте разделение на два предложения, '
                       'сохранив цитаты и математические разделители.')

    designation = r'(?:(?:[0-9]+[-‐‑])*[A-Za-z0-9]*[A-Za-z][A-Za-z0-9]*(?:[-‐‑][A-Za-z0-9]+)*|[А-ЯЁ]{2,}[0-9]*)'
    russian_word = r'[А-ЯЁ]?[а-яё]{2,}'
    phrase_pattern = rf'(?<![\w/\\])(?:{designation}[-‐‑]{russian_word}|{russian_word}[-‐‑]{designation})(?![\w/\\])'
    m['hyphenated_phrase_review_matches'] = list(dict.fromkeys(
        match.group() for match in re.finditer(phrase_pattern, prose)))
    if m['hyphenated_phrase_review_matches']:
        signals.append('Review hyphenated phrases: separate designations and Russian words, preserving exact names.')

    if m['words'] < MIN_WORDS:
        signals.append('Short sample: менее 300 слов в тексте. Проверьте конкретные формулировки.')
    if ref is not None and ref['words'] < MIN_WORDS:
        signals.append('Short reference: менее 300 слов в образце. Численное сравнение пропущено.')
    if m['words'] >= MIN_WORDS and (ref is None or ref['words'] >= MIN_WORDS):
        for key, (low, high) in LIMITS.items():
            if not low <= m[key] <= high:
                signals.append(f'Review {key}: {m[key]} outside orientation {low}..{high}.')

    if punctuation_dashes(prose):
        signals.append('Review dashes in context: preserve required en dashes in variable explanations '
                       'after formulas, mathematical signs and term hyphens.')
    suspects = [r'не претенду\w*', r'не следует воспринимать', r'всего лишь', r'не [^.!?]{1,100}, а (?:лишь |только )?']
    m['rhetoric_review_matches'] = [match.group() for pat in suspects for match in re.finditer(pat, prose, re.I)]
    if m['rhetoric_review_matches']:
        signals.append('Review contrasting/apologetic wording in context. Preserve technical negatives.')
    connectors = {'при этом', 'в этом случае', 'таким образом', 'отметим', 'рассмотрим', 'для этого', 'однако', 'кроме того'}
    for key, count in m.get('connectors_counts', {}).items():
        if key in connectors and count > 2 and count * 500 > 2 * m['words']:
            signals.append(f'Repeated connector: {key} ({count} occurrences).')
    result = {'metrics': m, 'review_signals': signals, 'verdict': 'Manual semantic and stylistic review required.'}
    if ref is not None:
        result['reference_metrics'] = ref
        result['comparison'] = compare(m, ref)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('text', type=Path)
    parser.add_argument('--reference', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    sources = [args.text]
    if args.reference is not None:
        sources.append(args.reference)
    report = check(*(path.read_text(encoding='utf-8-sig') for path in sources))
    write_report(report, args.output, sources)


if __name__ == '__main__':
    main()
