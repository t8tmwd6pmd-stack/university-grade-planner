"""Public Streamlit grade planner. No shared grade files or global user data.
Run: streamlit run app.py
Check calculations without Streamlit: python app.py --test
"""
import copy
import csv
import io
import json
import sys
import uuid
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_CEILING

CATEGORIES = ['Assignment', 'Problem set', 'Homework', 'Quiz', 'Online quiz',
              'Lab report', 'Lab performance', 'Lab practical', 'Pre-lab', 'Post-lab',
              'Midterm', 'Project', 'Design project', 'Presentation', 'Seminar',
              'Tutorial', 'Participation', 'Attendance', 'Discussion post',
              'Reading response', 'Essay', 'Research paper', 'Case study',
              'Portfolio', 'Peer evaluation', 'Oral exam', 'Practical exam',
              'Co-op task', 'Other']
FIELDS = ['Category', 'Assessment', 'Weight %', 'Mark', 'Out of', 'Due date']


def dec(value, label, maximum=None):
    try:
        result = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        raise ValueError(f'{label}: enter a number.')
    if not result.is_finite() or result < 0 or (maximum is not None and result > maximum):
        raise ValueError(f'{label}: use a number between 0 and {maximum}.' if maximum is not None else f'{label}: use a nonnegative number.')
    return result


def clean_rows(rows):
    if not isinstance(rows, list) or len(rows) > 1000:
        raise ValueError('Use a list of at most 1,000 assessments.')
    clean = []
    for index, raw in enumerate(rows, 1):
        if not isinstance(raw, dict):
            raise ValueError('Invalid assessment row.')
        row = {key: '' if raw.get(key) is None else str(raw.get(key, '')).strip() for key in FIELDS}
        if not any(row.values()):
            continue
        row['Category'] = row['Category'] or 'Other'
        row['Assessment'] = row['Assessment'] or f"{row['Category']} {index}"
        prefix = f"Row {index} ({row['Assessment']})"
        dec(row['Weight %'], prefix + ' weight', 100)
        row['Out of'] = row['Out of'] or '100'
        maximum = dec(row['Out of'], prefix + ' maximum mark')
        if maximum == 0:
            raise ValueError(prefix + ': maximum mark must be greater than zero.')
        if row['Mark']:
            dec(row['Mark'], prefix + ' mark', maximum)
        if row['Due date']:
            try:
                date.fromisoformat(row['Due date'])
            except ValueError:
                raise ValueError(prefix + ': use YYYY-MM-DD for the date, or leave blank.')
        clean.append(row)
    if sum((dec(r['Weight %'], 'Weight') for r in clean), Decimal(0)) > 100:
        raise ValueError('Assessment weights exceed 100%. Reduce the weights before continuing.')
    return clean


def calculate(rows, target, final_mark=''):
    rows = clean_rows(rows)
    target = dec(target, 'Target grade', 100)
    final_mark = str(final_mark).strip()
    if final_mark:
        dec(final_mark, 'Final exam mark', 100)
    total = sum((dec(r['Weight %'], 'Weight') for r in rows), Decimal(0))
    final_weight = Decimal(100) - total
    all_rows = list(rows)
    if final_weight:
        all_rows.append({'Category': 'Final exam', 'Assessment': 'Automatic final exam',
                         'Weight %': str(final_weight), 'Mark': final_mark, 'Out of': '100', 'Due date': ''})
    points = graded = Decimal(0)
    pending = []
    for row in all_rows:
        w = dec(row['Weight %'], 'Weight')
        if row['Mark']:
            graded += w
            points += w * dec(row['Mark'], 'Mark') / dec(row['Out of'], 'Maximum')
        elif w:
            pending.append(row)
    remaining = Decimal(100) - graded
    needed = (target - points) * 100 / remaining if remaining else None
    return dict(rows=rows, all_rows=all_rows, points=points, graded=graded,
                average=points*100/graded if graded else None, final_weight=final_weight,
                remaining=remaining, needed=needed, maximum=points+remaining,
                target=target, final_only=len(pending) == 1 and pending[0]['Category'] == 'Final exam')


def blank_course():
    return dict(name='New course', target='50', final='', rows=[])


def parse_backup(data):
    if not isinstance(data, dict) or data.get('version') != 1:
        raise ValueError('Choose a backup downloaded from this website.')
    courses = data.get('courses')
    if not isinstance(courses, list) or not 1 <= len(courses) <= 100:
        raise ValueError('Backup must contain between 1 and 100 courses.')
    result = {}
    for c in courses:
        if not isinstance(c, dict):
            raise ValueError('Invalid course.')
        s = calculate(c.get('rows', []), c.get('target', '50'), c.get('final', ''))
        result[uuid.uuid4().hex] = dict(name=str(c.get('name', 'Course'))[:200],
            target=str(s['target']), final=str(c.get('final', '')), rows=s['rows'])
    return result


def quick_result(average, final_weight, target):
    average = dec(average, 'Current average', 100)
    weight = dec(final_weight, 'Final weight', 100)
    rows = [] if weight == 100 else [dict(zip(FIELDS,
        ['Coursework', 'Completed coursework', str(100-weight), str(average), '100', '']))]
    return calculate(rows, target)


def points_result(points, final_weight, target):
    weight = dec(final_weight, 'Final weight', 100)
    completed = Decimal(100) - weight
    points = dec(points, 'Course points already earned', completed)
    rows = [] if completed == 0 else [dict(zip(FIELDS,
        ['Coursework', 'Completed coursework', str(completed), str(points), str(completed), '']))]
    return calculate(rows, target)


def show_result(st, result):
    needed = result['needed']
    if needed is None:
        heading = 'Your course grade'
        number = f"{result['points']:.2f}%"
        detail = 'Target reached.' if result['points'] >= result['target'] else 'Target not reached. No assessment weight remains.'
    elif needed > 100:
        heading = 'This target is out of reach'
        number = f"{result['maximum']:.2f}%"
        detail = 'Your highest possible course grade with 100% on all remaining work.'
    elif needed <= 0:
        heading = 'You have enough course points'
        number = '0%'
        detail = f"Needed on remaining work to reach {result['target']}% overall."
    else:
        heading = 'You need on your final' if result['final_only'] else 'You need across remaining work'
        number = f"{needed.quantize(Decimal('.01'), rounding=ROUND_CEILING)}%"
        detail = f"To finish with {result['target']}% overall."
        if not result['final_only']:
            detail += ' This is a weighted average, including ungraded assessments and the final.'
    st.markdown(f'<section class="answer" aria-live="polite"><div class="eyebrow">{heading}</div>'
                f'<div class="answer-number">{number}</div><p>{detail}</p></section>', unsafe_allow_html=True)
    with st.expander('See the calculation'):
        st.write(f"Course points earned: {result['points']:.2f} out of 100.")
        st.write(f"Weight still ungraded: {result['remaining']:.2f}%.")
        if needed is not None:
            st.write('Required average = (target − earned course points) ÷ remaining weight × 100.')


def quick_screen(st):
    st.title('What do you need on your final?')
    st.write('Three numbers. One clear answer.')
    basis = st.radio('Which number do you have?',
        ['Course points already earned', 'Average on completed work'], key='quick_basis')
    use_points = basis == 'Course points already earned'
    if use_points:
        st.caption('Enter points already earned toward the full course total of 100. Example: 70 points earned + 5 more points = 75 overall.')
    else:
        st.caption('Enter your average on completed coursework. Example: a 70% average on coursework worth 75% earns 52.5 course points.')
    with st.container(border=True):
        a, b, c = st.columns(3)
        avg = a.number_input('Points earned (out of 100 course points)' if use_points else 'Average on completed work (%)',
            0.0, 100.0, value=None, placeholder='Example: 70',
            key='quick_points' if use_points else 'quick_average')
        weight = b.number_input('Final exam weight (%)', 0.0, 100.0, value=None,
            placeholder='Example: 40', key='quick_weight', help='Find this percentage in your course outline.')
        target = c.number_input('Target course grade (%)', 0.0, 100.0, value=None,
            placeholder='Example: 70', key='quick_target')
        st.caption('Use this calculator when only the final remains. Press Enter or click outside a field to update.')
    if all(v is not None for v in (avg, weight, target)):
        try:
            result = points_result(avg, weight, target) if use_points else quick_result(avg, weight, target)
            show_result(st, result)
            if result['needed'] is not None and 0 <= result['needed'] <= 100:
                st.caption(f"{result['points']:.2f} points earned + {result['target'] - result['points']:.2f} points from the final = {result['target']} overall.")
        except ValueError as error:
            st.error(str(error))
    else:
        st.markdown('<section class="answer empty"><div class="eyebrow">YOUR ANSWER</div>'
                    '<h3>Enter the three numbers above</h3><p>Your required final mark will appear here.</p></section>', unsafe_allow_html=True)
    st.write('Don’t know your current average, or still have ungraded coursework?')
    st.button('Add my assessments instead', on_click=lambda: st.session_state.update(mode='Add assessments'),
              type='primary', use_container_width=True)


def assessment_screen(st):
    if 'courses' not in st.session_state:
        cid = uuid.uuid4().hex
        st.session_state.courses = {cid: blank_course()}
        st.session_state.course_choice = cid
    courses = st.session_state.courses
    if 'next_course' in st.session_state:
        st.session_state.course_choice = st.session_state.pop('next_course')
    st.title('Build your course grade')
    st.write('Add your marks. We’ll work out your average and final exam weight.')
    with st.expander('Your courses'):
        if st.button('+ Add another course'):
            cid = uuid.uuid4().hex
            courses[cid] = blank_course()
            st.session_state.course_choice = cid
        cid = st.selectbox('Choose a course', list(courses), key='course_choice',
            format_func=lambda k: courses[k]['name'] or 'Unnamed course')
        courses[cid]['name'] = st.text_input('Course name (optional)', courses[cid]['name'], key='name_'+cid)
    course = courses[cid]
    # Keep grades in the course model when Streamlit cleans up hidden widgets.
    target = st.number_input('Target course grade (%)', 0.0, 100.0,
        value=float(course['target']), key='target_'+cid)
    course['target'] = str(target)
    st.subheader('Your assessments')
    st.caption('Add each item separately, or enter one average for a whole category such as Labs.')
    buttons = st.columns(4)
    for col, category in zip(buttons, ['Midterm', 'Lab report', 'Assignment', 'Quiz']):
        if col.button('+ '+('Labs' if category == 'Lab report' else category), key='add_'+category):
            count = 1 + sum(r.get('Category') == category for r in course['rows'])
            course['rows'].append(dict(zip(FIELDS, [category, f'{category} {count}', '', '', '100', ''])))
    with st.expander('More assessment types'):
        category = st.selectbox('Assessment type', CATEGORIES)
        if st.button('+ Add selected type'):
            count = 1 + sum(r.get('Category') == category for r in course['rows'])
            course['rows'].append(dict(zip(FIELDS, [category, f'{category} {count}', '', '', '100', ''])))
    if not course['rows']:
        st.info('Start with a button above. For example, choose + Midterm.')
    incomplete = False
    for i, row in enumerate(course['rows']):
        prefix = f'{cid}_{i}_'
        with st.container(border=True):
            namecol, removecol = st.columns([5, 1])
            row['Assessment'] = namecol.text_input('Assessment name', row['Assessment'], key=prefix+'name')
            if removecol.button('Remove', key=prefix+'remove'):
                st.session_state.removed = (cid, i, copy.deepcopy(row))
                course['rows'].pop(i)
                # Indices change after removal. Clear row widget state to prevent shifted marks.
                for key in list(st.session_state):
                    if key.startswith(cid+'_'):
                        del st.session_state[key]
                st.rerun()
            markcol, weightcol = st.columns(2)
            mark = markcol.number_input('Your mark', min_value=0.0,
                value=float(row['Mark']) if row['Mark'] else None,
                placeholder='Leave blank if ungraded', key=prefix+'mark')
            weight = weightcol.number_input('Worth (% of course)', 0.0, 100.0,
                value=float(row['Weight %']) if row['Weight %'] else None,
                placeholder='Example: 20', key=prefix+'weight')
            with st.expander('Mark out of something other than 100? Optional details'):
                possible = st.number_input('Out of', min_value=0.01, value=float(row['Out of'] or '100'), key=prefix+'possible')
                row['Due date'] = st.text_input('Due date (YYYY-MM-DD, optional)', row.get('Due date', ''), key=prefix+'due')
            row['Mark'] = '' if mark is None else str(mark)
            row['Weight %'] = '' if weight is None else str(weight)
            row['Out of'] = str(possible)
            if weight is None:
                incomplete = True
                st.caption('Enter how much this assessment is worth to include it in your calculation.')
    if st.session_state.get('removed', (None,))[0] == cid:
        if st.button('Undo last removal'):
            _, index, row = st.session_state.pop('removed')
            course['rows'].insert(index, row)
            for key in list(st.session_state):
                if key.startswith(cid+'_'):
                    del st.session_state[key]
            st.rerun()
    with st.expander('Already received your final exam mark?'):
        final = st.number_input('Final exam mark (%)', 0.0, 100.0,
            value=float(course['final']) if course['final'] else None,
            placeholder='Leave blank until graded', key='final_'+cid)
        course['final'] = '' if final is None else str(final)
    result = None
    if course['rows'] and not incomplete:
        try:
            result = calculate(course['rows'], course['target'], course['final'])
            st.caption(f"Your final exam automatically fills the remaining {result['final_weight']:.2f}% of course weight.")
            show_result(st, result)
            if result['average'] is not None:
                st.write(f"Your average on graded work: {result['average']:.2f}%")
        except ValueError as error:
            st.error(str(error))
    elif incomplete:
        st.info('Fill in the missing assessment weights to see your answer.')
    with st.expander('Save, restore or export your courses'):
        st.caption('Download a backup before closing or refreshing. Entries last only for this browser session.')
        backup = dict(version=1, courses=list(courses.values()))
        valid = True
        try:
            parse_backup(backup)
        except ValueError:
            valid = False
        st.download_button('Download backup', json.dumps(backup, indent=2), 'grade_planner_backup.json',
            'application/json', disabled=not valid)
        if not valid:
            st.caption('Complete missing weights and correct invalid marks in your courses before saving.')
        if result:
            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow(FIELDS)
            for row in result['all_rows']:
                writer.writerow([("'"+row[k]) if row[k].startswith(('=', '+', '-', '@')) else row[k] for k in FIELDS])
            st.download_button('Export spreadsheet (CSV)', output.getvalue(), 'assessments.csv', 'text/csv')
        uploaded = st.file_uploader('Choose a previous backup', type=['json'])
        if st.button('Restore backup', disabled=uploaded is None):
            try:
                if uploaded.size > 2_000_000:
                    raise ValueError('Backup must be smaller than 2 MB.')
                restored = parse_backup(json.loads(uploaded.getvalue()))
                courses.update(restored)
                st.session_state.next_course = next(iter(restored))
                st.rerun()
            except (ValueError, TypeError, KeyError, UnicodeDecodeError) as error:
                st.error(str(error))


def main():
    import streamlit as st
    st.set_page_config(page_title='University Grade Planner', page_icon='🎓', layout='centered')
    st.markdown('''<style>
    .stApp {background:#0d1424;color:#eef2ff;color-scheme:dark;}
    [data-testid="stHeader"] {background:#0d1424;}
    .block-container {max-width:980px;padding-top:2.5rem;padding-bottom:3rem;}
    h1 {letter-spacing:-1.5px;font-size:clamp(1.9rem,4vw,2.8rem)!important;line-height:1.15!important;}
    h1,h2,h3,p,label,[data-testid="stWidgetLabel"] p {color:#eef2ff;}
    [data-testid="stCaptionContainer"] p {color:#aebbd2;}
    [data-testid="stVerticalBlockBorderWrapper"] {border-radius:18px!important;}
    /* Pair foreground and background on the actual controls, not only wrappers.
       Streamlit's light theme and mobile Safari style inner inputs separately. */
    [data-baseweb="input"], [data-baseweb="base-input"],
    [data-baseweb="select"]>div,
    .stApp input:not([type="radio"]):not([type="checkbox"]), .stApp textarea {
        background-color:#19243a!important;
        color:#eef2ff!important;
        -webkit-text-fill-color:#eef2ff!important;
        caret-color:#c5fa85!important;
        color-scheme:dark;
        border-radius:10px!important;
    }
    .stApp input::placeholder, .stApp textarea::placeholder {
        color:#aebbd2!important;-webkit-text-fill-color:#aebbd2!important;opacity:1!important;
    }
    .stApp input:disabled {
        color:#aebbd2!important;-webkit-text-fill-color:#aebbd2!important;opacity:1!important;
    }
    .stApp input:-webkit-autofill, .stApp input:-webkit-autofill:focus {
        -webkit-box-shadow:0 0 0 1000px #19243a inset!important;
        -webkit-text-fill-color:#eef2ff!important;
        caret-color:#c5fa85!important;
    }
    [data-testid="stNumberInput"] button {
        background-color:#19243a!important;color:#eef2ff!important;
    }
    [data-baseweb="select"] span {color:#eef2ff!important;}
    [data-baseweb="popover"] [role="listbox"],
    [data-baseweb="popover"] [role="option"] {
        background-color:#19243a!important;color:#eef2ff!important;
    }
    [data-baseweb="popover"] [role="option"][aria-selected="true"] {
        background-color:#30445f!important;
    }
    .stApp input:focus-visible, .stApp button:focus-visible {
        outline:2px solid #b6f36b!important;outline-offset:2px;
    }
    [data-testid="stExpander"] details,
    [data-testid="stFileUploaderDropzone"] {
        background-color:#131f32!important;color:#eef2ff!important;
    }
    button[kind="primary"] {background:#b6f36b!important;color:#10210a!important;border:0!important;border-radius:12px!important;}
    button[kind="primary"] p {color:#10210a!important;}
    button[kind="secondary"] {background:#19243a;color:#eef2ff;border-color:#40516d;border-radius:10px;}
    .brand {font-size:.8rem;letter-spacing:.15em;color:#b6f36b;font-weight:700;margin-bottom:1rem;}
    .answer {background:linear-gradient(125deg,#1c3540,#17253b);border:1px solid #3c6267;border-radius:22px;padding:28px 32px;margin:18px 0;}
    .eyebrow {font-size:.95rem;font-weight:600;color:#c1d8df;}
    .answer-number {font-size:clamp(3.2rem,9vw,5rem);font-weight:750;letter-spacing:-3px;color:#c5fa85;line-height:1.2;margin:8px 0;}
    .answer p {color:#d7e4ed;margin-bottom:0;}
    .empty {border-style:dashed;background:#131f32;}
    @media(max-width:600px){.block-container{padding:1.5rem 1rem;}.answer{padding:22px;}}
    </style>''', unsafe_allow_html=True)
    st.markdown('<div class="brand">UNIVERSITY GRADE PLANNER</div>', unsafe_allow_html=True)
    # Retain quick inputs when switching to assessment mode and back.
    for key in ('quick_average', 'quick_points', 'quick_basis', 'quick_weight', 'quick_target', 'course_choice'):
        if key in st.session_state:
            st.session_state[key] = st.session_state[key]
    mode = st.radio('Calculation method', ['Quick calculator', 'Add assessments'], horizontal=True,
        key='mode', label_visibility='collapsed')
    if mode == 'Quick calculator':
        quick_screen(st)
    else:
        assessment_screen(st)
    st.divider()
    st.caption('Weighted grades only. Check your course outline for separate exam or lab pass requirements, dropped marks and bonus rules.')


def self_test():
    def r(w, mark='', maximum='100'):
        return dict(zip(FIELDS, ['Midterm', 'Test', str(w), str(mark), str(maximum), '']))
    assert calculate([r(60, 60)], 50)['needed'] == 35
    assert calculate([r(20, 15, 20), r(20, 18, 20), r(10, 8, 10)], 70)['needed'] == 58
    assert calculate([r(20, 0)], 50)['average'] == 0
    assert calculate([r(20)], 50)['average'] is None
    assert calculate([r(60, 60)], 50, '70')['points'] == 64
    assert calculate([r(100, 75)], 50)['needed'] is None
    assert calculate([r(60, 60)], 90)['needed'] == 135
    assert calculate([r(60, 90)], 50)['needed'] < 0
    assert calculate([r(20, 80), r(40)], 50)['final_only'] is False
    assert calculate([], 50)['final_weight'] == 100
    for bad in [[r(101)], [r(-1)], [r(10, 101)], [r(10, 4, 0)], [r(10, 'nan')], [r(60), r(60)]]:
        try:
            calculate(bad, 50)
            raise AssertionError('Invalid input accepted')
        except ValueError:
            pass
    restored = parse_backup(dict(version=1, courses=[dict(name='Mechanics', target='50', final='', rows=[r(60,60)])]))
    assert calculate(next(iter(restored.values()))['rows'], 50)['needed'] == 35
    assert quick_result(75, 40, 70)['needed'] == Decimal('62.5')
    assert quick_result(60, 40, 50)['needed'] == 35
    assert quick_result(75, 0, 70)['points'] == 75
    assert quick_result(75, 0, 70)['needed'] is None
    assert quick_result(0, 100, 70)['needed'] == 70
    assert quick_result(90, 40, 50)['needed'] < 0
    assert quick_result(60, 40, 90)['needed'] > 100
    assert quick_result(0, 40, 0)['needed'] == 0
    assert quick_result(0, 40, 50)['average'] == 0
    for args in [('nan', 40, 70), (75, -1, 70), (75, 101, 70), (75, 40, 101)]:
        try:
            quick_result(*args)
            raise AssertionError('Invalid quick input accepted')
        except ValueError:
            pass
    pending = dict(name='Multiple midterms', target='70', final='', rows=[r(20, 15, 20), r(20)])
    restored = next(iter(parse_backup(dict(version=1, courses=[pending])).values()))
    outcome = calculate(restored['rows'], restored['target'])
    assert outcome['needed'] == Decimal('68.75')
    assert outcome['final_only'] is False
    assert outcome['final_weight'] == 60
    assert points_result(70, 25, 75)['needed'] == 20
    assert quick_result(70, 25, 75)['needed'] == 90
    assert points_result(70, 25, 75)['points'] == 70
    assert points_result(0, 100, 75)['needed'] == 75
    assert points_result(70, 0, 75)['needed'] is None
    assert points_result(70, 25, 60)['needed'] < 0
    assert points_result(20, 25, 75)['needed'] > 100
    for args in [(80, 25, 75), (1, 100, 75), ('nan', 25, 75)]:
        try:
            points_result(*args)
            raise AssertionError('Invalid course points accepted')
        except ValueError:
            pass
    print('43 calculation, validation and backup checks passed.')


if __name__ == '__main__':
    if '--test' in sys.argv:
        self_test()
    else:
        import streamlit as st
        if 'next_course' in st.session_state:
            st.session_state.course_choice = st.session_state.pop('next_course')
        main()
