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


def main():
    import streamlit as st
    st.set_page_config(page_title='University Grade Planner', page_icon='🎓', layout='wide')
    st.markdown('''<style>
    .stApp {background: #101827; color: #edf2fc;}
    [data-testid="stHeader"] {background: #101827;}
    [data-testid="stSidebar"] {background: #172238;}
    [data-testid="stMetric"] {background: #1b2941; padding: 20px; border-radius: 16px; border: 1px solid #2c3f5f;}
    .block-container {max-width: 1280px; padding-top: 2rem;}
    h1 {letter-spacing: -1px;}
    </style>''', unsafe_allow_html=True)
    if 'courses' not in st.session_state:
        cid = uuid.uuid4().hex
        st.session_state.courses = {cid: blank_course()}
        st.session_state.course_choice = cid
    courses = st.session_state.courses
    with st.sidebar:
        st.title('Your courses')
        if st.button('+ Add course', use_container_width=True):
            cid = uuid.uuid4().hex
            courses[cid] = blank_course()
            st.session_state.course_choice = cid
        cid = st.selectbox('Choose a course', list(courses),
                           format_func=lambda k: courses[k]['name'] or 'Unnamed course', key='course_choice')
        st.caption('Your entries stay in this browser session. Download a backup before refreshing or closing the page.')
    course = courses[cid]
    st.title('University Grade Planner')
    st.caption('Every assessment. One clear target. Unassigned weight automatically becomes your final exam.')
    left, middle, right = st.columns([3, 1, 1])
    course['name'] = left.text_input('Course name', value=course['name'], key='name_'+cid)
    course['target'] = middle.text_input('Target grade (%)', value=course['target'], key='target_'+cid)
    course['final'] = right.text_input('Final exam mark (%)', value=course['final'], key='final_'+cid, placeholder='Leave blank until graded')
    cards = st.empty()
    message = st.empty()
    st.subheader('Assessments')
    st.caption('Edit cells directly. Add a row with + below the table. Select rows to delete them. Blank marks mean pending; 0 means a graded zero.')
    if st.session_state.get('editor_course') != cid:
        st.session_state.editor_course = cid
        st.session_state.editor_base = copy.deepcopy(course['rows'])
        st.session_state.editor_token = uuid.uuid4().hex
    # Stable input avoids applying editor deltas twice on successive reruns.
    base = st.session_state.editor_base
    if not base:
        base = [{field: '' for field in FIELDS}]
    edited = st.data_editor(base, num_rows='dynamic', hide_index=True,
        use_container_width=True, key='editor_'+st.session_state.editor_token,
        column_order=FIELDS,
        column_config={
            'Category': st.column_config.SelectboxColumn('Category', options=CATEGORIES),
            'Assessment': st.column_config.TextColumn('Assessment name'),
            'Weight %': st.column_config.TextColumn('Course weight %', help='Whole-course weight. Five equal labs worth 20% total = 4% each.'),
            'Mark': st.column_config.TextColumn('Earned mark'),
            'Out of': st.column_config.TextColumn('Out of', help='Defaults to 100 when blank.'),
            'Due date': st.column_config.TextColumn('Due date', help='YYYY-MM-DD, optional')})
    course['rows'] = edited
    valid = False
    try:
        result = calculate(edited, course['target'], course['final'])
        valid = True
        with cards.container():
            a, b, c, d = st.columns(4)
            a.metric('Current weighted average', f"{result['average']:.2f}%" if result['average'] is not None else '—')
            b.metric('Course points earned', f"{result['points']:.2f} / 100")
            c.metric('Automatic final weight', f"{result['final_weight']:.2f}%")
            needed = result['needed']
            label = 'Final complete' if needed is None else ('>100%' if needed > 100 else f"{max(Decimal(0), needed).quantize(Decimal('.01'), rounding=ROUND_CEILING)}%")
            d.metric('Required remaining average', label)
        if needed is None:
            message.info(f"Final course grade: {result['points']:.2f}%. Target " + ('reached.' if result['points'] >= result['target'] else 'not reached.'))
        elif needed > 100:
            message.warning(f"Target is above your maximum possible course grade of {result['maximum']:.2f}%.")
        elif needed <= 0:
            message.success('You already earned enough points for this target. Separate exam passing requirements still apply.')
        else:
            scope = 'on your final exam' if result['final_only'] else 'as a weighted average across all remaining work, including the final'
            message.info(f"To reach {result['target']}%, you need {label} {scope}.")
        if result['final_weight']:
            st.caption(f"Automatic final exam: {result['final_weight']:.2f}% of the course. Use the final mark field above when you receive its grade.")
        if not result['rows']:
            st.info('Start by adding your coursework. Until then, the automatic final accounts for 100% of the course.')
    except ValueError as error:
        message.error(str(error))
    st.caption('Standard weighted grading only. Separate pass requirements, bonus marks, dropped assessments and grade curves need separate checks.')
    with st.sidebar:
        st.divider()
        st.subheader('Keep your work')
        backup = dict(version=1, courses=list(courses.values()))
        backup_valid = True
        try:
            parse_backup(backup)
        except ValueError:
            backup_valid = False
        st.download_button('Download course backup', json.dumps(backup, indent=2),
            file_name='grade_planner_backup.json', mime='application/json', disabled=not backup_valid)
        if not backup_valid:
            st.caption('Finish or fix incomplete rows in your courses to enable a restorable backup.')
        if valid:
            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow(FIELDS)
            for row in result['all_rows']:
                writer.writerow([("'"+row[k]) if row[k].startswith(('=', '+', '-', '@')) else row[k] for k in FIELDS])
            st.download_button('Export current course CSV', output.getvalue(), 'assessments.csv', 'text/csv')
        uploaded = st.file_uploader('Restore website backup', type=['json'])
        if st.button('Restore backup', disabled=uploaded is None):
            try:
                if uploaded.size > 2_000_000:
                    raise ValueError('Backup must be smaller than 2 MB.')
                restored = parse_backup(json.loads(uploaded.getvalue()))
                st.session_state.courses.update(restored)
                st.session_state.next_course = next(iter(restored))
                st.session_state.pop('editor_course', None)
                st.rerun()
            except (ValueError, TypeError, KeyError, UnicodeDecodeError) as error:
                st.error(str(error))
        st.caption('Grades are processed on the hosting server for this session. This app does not write them to shared files or a database.')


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
    print('17 calculation, validation and backup checks passed.')


if __name__ == '__main__':
    if '--test' in sys.argv:
        self_test()
    else:
        import streamlit as st
        if 'next_course' in st.session_state:
            st.session_state.course_choice = st.session_state.pop('next_course')
        main()
