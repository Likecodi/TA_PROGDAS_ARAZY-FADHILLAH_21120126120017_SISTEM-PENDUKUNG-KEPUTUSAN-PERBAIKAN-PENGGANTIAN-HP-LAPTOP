import json
import numpy as np
import pandas as pd
import pytest
import joblib
from pathlib import Path
from PySide6.QtWidgets import QApplication
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.pipeline import Pipeline
from sklearn.tree import DecisionTreeClassifier
from sklearn.naive_bayes import BernoulliNB
from src.data_service import (DataService, HPProfile, LaptopProfile, DeviceProfile, parse_cost_rows, pick_market_options,
                                     check_cost_coverage, describe_cost, to_number)
from src.questionnaire import Questionnaire
from src.history_service import HistoryService
from src.model_service import ModelService
from src.config import MODEL_FILES, WORKBOOK_PATH
from src.ui import MainWindow
from src.analysis_page import AnalysisPage, SETUP, DIAGNOSIS, RESULT

class MissingFlags(BaseEstimator, TransformerMixin):
    def fit(self, X, y=None): self.n_features_in_ = X.shape[1]; return self
    def transform(self, X):
        a=np.asarray(X,dtype=float); m=np.isnan(a); return np.c_[np.nan_to_num(a,nan=0),m.astype(float)]

@pytest.fixture
def bundle_file(tmp_path):
    x=pd.DataFrame([[0,0],[0,1],[1,0],[1,1],[1,1],[0,0]],columns=['Phone_Dead','Cannot_Charge'])
    y=np.array(['power','charge','power','charge','charge','power'])
    models={}
    for name,clf in [('decision_tree',DecisionTreeClassifier(random_state=2)),('naive_bayes',BernoulliNB())]:
        model=Pipeline([('missing',MissingFlags()),('classifier',clf)]).fit(x,y); models[name]=model
    path=tmp_path/'hp.joblib'; joblib.dump({'device_type':'hp','models':models,'metadata':{'feature_names':list(x.columns),'class_names':['charge','power'],'training_timestamp':'fixture','metrics_full_input':{},'metrics_partial_input':{}}},path)
    return path

def test_workbook_and_feature_mapping():
    svc=DataService(); assert len(pd.ExcelFile(WORKBOOK_PATH).sheet_names)==6
    assert svc.feature_names('hp')[0]=='Battery_Drains_Fast'
    with pytest.raises(ValueError): svc.feature_names('tablet')

def test_unknown_and_questionnaire_undo_branch():
    q=Questionnaire(['Phone_Dead','Cannot_Charge','Charging_Slow','Camera_Blurry'],'hp')
    first=q.available(); assert first is not None
    q.answer(first,1); assert first in q.answers and q.undo() and first not in q.answers
    q.answer(first,None); assert q.answers[first] is None
    assert np.isnan(q.input_frame().iloc[0][q.feature_names[-1]])
    assert len(q.asked_order)==1

def test_reference_lookup_and_cost_validation():
    svc=DataService()
    assert svc.cost_problems==[]
    assert svc.cost_lookup('hp','Android','Battery')==(78000.0,500000.0,184000.0)
    assert svc.cost_lookup('hp','iOS','battery')==(74000.0,915000.0,457000.0)
    assert svc.cost_lookup('laptop','Windows','RAM_Memory')==(250000.0,800000.0,525000.0)
    assert svc.cost_lookup('hp','Android','not-a-class') is None

def test_history_safe_roundtrip_and_corrupt_file_backed_up(tmp_path):
    path=tmp_path/'history.json'; hist=HistoryService(path)
    hist.add({'id':'x','answers':{'unknown':None},'number':np.int64(3),'category':'Android'})
    assert hist.get('x')['answers']['unknown'] is None and hist.get('x')['number']==3 and hist.get('x')['category']=='Android'
    assert json.loads(path.read_text())[0]['id']=='x'
    assert hist.filter('x') and hist.filter('android') and hist.delete('x') and hist.read_all()==[]
    path.write_text('{bad')
    assert hist.read_all()==[]
    backups=list(tmp_path.glob('history.rusak-*.json')); assert len(backups)==1 and backups[0].read_text()=='{bad' and not path.exists()
    hist.add({'id':'y'}); assert [r['id'] for r in hist.read_all()]==['y']

def test_history_empty_and_wrong_shape_files_do_not_crash(tmp_path):
    path=tmp_path/'history.json'; hist=HistoryService(path)
    path.write_text('');            assert hist.read_all()==[] and not list(tmp_path.glob('*.rusak-*'))
    path.write_text('  \n');         assert hist.read_all()==[]
    path.write_text('{"a": 1}');    assert hist.read_all()==[] and len(list(tmp_path.glob('*.rusak-*')))==1
    path.write_text('[1, 2]');      assert hist.read_all()==[]

def test_history_atomic_write_leaves_no_temp_files_and_caps_entries(tmp_path, monkeypatch):
    import src.history_service as hs
    hist=HistoryService(tmp_path/'h.json'); hist.add({'id':'a'})
    assert [p.name for p in tmp_path.iterdir()]==['h.json']
    monkeypatch.setattr(hs,'MAX_HISTORY_ENTRIES',1)
    with pytest.raises(RuntimeError): hist.add({'id':'b'})
    assert [r['id'] for r in hist.read_all()]==['a']

def test_model_independent_predictions_partial_and_reload(bundle_file,tmp_path):
    svc=ModelService({'hp':bundle_file}); frame=pd.DataFrame([[np.nan,1]],columns=['Phone_Dead','Cannot_Charge'])
    result=svc.predict('hp',frame)
    assert set(result)=={'decision_tree','naive_bayes'}
    assert all(r['prediction'] in ('charge','power') for r in result.values())
    loaded=joblib.load(bundle_file); assert list(loaded['metadata']['feature_names'])==list(frame.columns)
    with pytest.raises(ValueError): svc.predict('hp',frame[['Cannot_Charge','Phone_Dead']])

@pytest.fixture(scope='session')
def qt_app():
    app=QApplication.instance() or QApplication([])
    return app


def _rows(*items):
    return [dict(zip(['category', 'fault', 'min', 'max', 'estimate'], item)) for item in items]

def test_profile_category_validation_and_inheritance():
    assert issubclass(HPProfile,DeviceProfile) and issubclass(LaptopProfile,DeviceProfile)
    assert HPProfile('','','iOS').label()=='HP · iOS' and LaptopProfile(category='Mac').label()=='Laptop · Mac'
    with pytest.raises(ValueError): HPProfile(category='Windows')
    with pytest.raises(ValueError): LaptopProfile()

def test_cost_validation_text_numbers_and_negative():
    costs,problems=parse_cost_rows(_rows(['Android',' Battery ','Rp 100.000','250000','175000'],['Android','LCD',-1,5,2],['Android','Speaker','abc',5,2]),'hp')
    assert costs[('hp','android','battery')]==(100000.0,250000.0,175000.0)
    assert len(problems)==2 and to_number('1.350.000')==1350000.0

def test_cost_validation_order_and_duplicates():
    costs,problems=parse_cost_rows(_rows(['Android','Battery',100,200,300],['Android','LCD',100,200,150],['Android','LCD',100,200,150]),'hp')
    assert ('hp','android','lcd') in costs and any('ganda' in p for p in problems) and any('Urutan' in p for p in problems)

def test_cost_coverage_every_class_every_category():
    svc=DataService()
    for kind in ('hp','laptop'):
        classes=joblib.load(MODEL_FILES[kind])['metadata']['class_names']
        assert check_cost_coverage(svc.costs,kind,classes)==[]
    assert check_cost_coverage({}, 'hp', ['Battery'])

def test_cost_display_rules():
    svc=DataService()
    same=describe_cost(svc.cost_lookup('laptop','Mac','RAM_Memory'))
    assert same['headline']=='Sekitar Rp800.000' and same['range']=='' and 'harga mulai' in same['note']
    low=describe_cost(svc.cost_lookup('hp','iOS','Camera'))
    assert low['headline']=='Mulai dari Rp64.000' and 'kisaran' in low['range']
    wide=describe_cost(svc.cost_lookup('laptop','Mac','Touchscreen'))
    assert 'rentang lebar' in wide['note'].lower() and wide['headline']=='Perkiraan Rp4.099.000'
    assert describe_cost(None)['headline']=='Belum tersedia'


def test_golden_encoding_unchanged():
    golden=json.loads(Path(__file__).with_name('golden_encoding.json').read_text())
    svc=DataService()
    for kind,features in golden.items():
        assert list(features)==svc.feature_names(kind)
        for feature,expected in features.items():
            for label,value in (('Ya',1),('Tidak',0),('Tidak tahu',None)):
                q=Questionnaire(svc.feature_names(kind),kind); q.answer(feature,value)
                got=q.input_frame().iloc[0][feature]
                assert (None if pd.isna(got) else int(got))==expected[label]


import re
from src.question_texts import QUESTION_TEXTS
JARGON = ["IC", "eMMC", "flex", "backlight", "ghost", "BIOS", "firmware", "bootloop", "mainboard", "RAM", "SSD", "LCD", "PA", "CPU", "boot"]

def _bundle_features(kind):
    return joblib.load(MODEL_FILES[kind])['metadata']['feature_names']

@pytest.mark.parametrize('kind',['hp','laptop'])
def test_question_features_match_model_bundle(kind):
    assert set(QUESTION_TEXTS[kind])==set(_bundle_features(kind))
    assert list(DataService().feature_names(kind))==_bundle_features(kind)

@pytest.mark.parametrize('kind',['hp','laptop'])
def test_question_text_rules(kind):
    seen=set()
    for feature,(text,help_text,example) in QUESTION_TEXTS[kind].items():
        assert text.strip() and help_text.strip() and example.strip(), feature
        assert text.endswith('?') and 8<=len(text.split())<=20, feature
        assert text not in seen, f'teks ganda: {feature}'; seen.add(text)
        for term in JARGON:
            if re.search(rf'\b{term}\b',text): assert term in help_text, f'{feature}: istilah {term} di teks tanpa penjelasan di help'


from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from src.mascot import MascotWidget
from src.config import COLORS, MASCOT_STATES, MIN_ANSWERED, MASCOT_DIR, MIN_WINDOW_SIZE
QSS = Path(__file__).resolve().parents[1] / 'src' / 'theme.qss'

@pytest.fixture
def window(qt_app, tmp_path):
    qt_app.setStyleSheet(QSS.read_text(encoding='utf-8'))
    w = MainWindow(history_service=HistoryService(tmp_path / 'history.json'))
    w.analysis.ask = lambda *args, **kwargs: True
    w.analysis.tell = lambda *args, **kwargs: None
    w.resize(1180, 760); w.show(); w.activateWindow(); QTest.qWaitForWindowActive(w)
    yield w
    w.close()

def start(window, device='hp', category='Android'):
    page = window.analysis
    page.device_buttons[device].click(); page.category_buttons[category].click(); page.start_button.click()
    return page

def shot(window, name):
    QApplication.processEvents(); assert not window.grab().isNull()

def test_gui_smoke_three_pages_and_navigation(window):
    assert window.stack.count() == 3 and isinstance(window.pages['Analisis'], AnalysisPage)
    assert window.minimumWidth() >= MIN_WINDOW_SIZE[0] - 1 and window.minimumHeight() >= MIN_WINDOW_SIZE[1] - 1
    for page in ('Log Analisis', 'Informasi Model', 'Analisis'):
        window.navigate(page); assert window.stack.currentWidget() is window.pages[page]
    shot(window, 'v3_01_persiapan')

def test_setup_stage_requires_category(window):
    page = window.analysis
    assert page.stages.currentIndex() == SETUP and not page.start_button.isEnabled()
    assert page.category_title.isHidden()
    page.device_buttons['hp'].click()
    assert [n for n, b in page.category_buttons.items() if not b.isHidden()] == ['Android', 'iOS']
    assert not page.start_button.isEnabled()
    page.category_buttons['iOS'].click(); assert page.start_button.isEnabled()
    page.device_buttons['laptop'].click()
    assert not page.start_button.isEnabled() and [n for n, b in page.category_buttons.items() if not b.isHidden()] == ['Mac', 'Windows']
    assert page.details.isHidden()
    shot(window, 'v3_02_persiapan_kategori')

def test_one_click_answer_back_and_undo_restores_queue(window):
    page = start(window); session = page.session
    assert page.stages.currentIndex() == DIAGNOSIS and page.chip.text() == 'HP · Android'
    first = page._current; before = (dict(session.answers), list(session.asked_order), list(session.queue))
    page.answer(1)
    assert session.answers[first] == 1 and page._current != first and page.counter.text() == 'Pertanyaan 2 dari ±20'
    assert page.back_button.isEnabled()
    page.go_back()
    assert (dict(session.answers), list(session.asked_order), list(session.queue)) == before and page._current == first
    page.go_back()
    assert page.stages.currentIndex() == SETUP

def test_skip_is_nan_not_zero_in_ui_flow(window):
    page = start(window); feature = page._current
    page.answer(None)
    assert page.session.answers[feature] is None and np.isnan(page.session.input_frame().iloc[0][feature])

def test_finish_needs_min_answers_and_asks_confirmation(window):
    page = start(window)
    assert not page.finish_button.isEnabled()
    for _ in range(MIN_ANSWERED - 1): page.answer(0)
    assert not page.finish_button.isEnabled()
    page.answer(None)
    assert not page.finish_button.isEnabled()
    page.answer(1); assert page.finish_button.isEnabled()
    asked = []; page.ask = lambda *a, **k: asked.append(a[0]) or False
    page.finish_diagnosis(); assert asked and page.stages.currentIndex() == DIAGNOSIS

def test_keyboard_shortcuts(window):
    page = start(window); first = page._current
    QTest.keyClick(window, Qt.Key.Key_2); assert page.session.answers[first] == 0
    QTest.keyClick(window, Qt.Key.Key_1); assert list(page.session.answers.values()) == [0, 1]
    QTest.keyClick(window, Qt.Key.Key_3); assert len(page.session.answers) == 3
    QTest.keyClick(window, Qt.Key.Key_Backspace); assert len(page.session.answers) == 2

def test_review_changes_recompute_and_keep_undo(window):
    page = start(window); session = page.session
    for v in (1, 0, 1): page.answer(v)
    from src.widgets import ReviewDialog
    dialog = ReviewDialog(session.review())
    combo, _ = dialog.combos[session.asked_order[0]]; combo.setCurrentIndex(combo.findData(0))
    assert dialog.changes() == {session.asked_order[0]: 0}
    for feature, value in dialog.changes().items(): session.answer(feature, value)
    assert session.answers[session.asked_order[0]] == 0
    assert len(set(session.asked_order)) == len(session.asked_order)
    assert session.undo() and session.answers[session.asked_order[0]] == 1

def test_result_stage_cost_save_and_new_diagnosis(window):
    page = start(window, 'laptop', 'Mac')
    for v in (1, 1, 0, 1, 1, 0, 1): page.answer(v)
    page.show_results()
    assert page.stages.currentIndex() == RESULT and page.result_chip.text() == 'Laptop · Mac'
    for widgets in page.model_cards.values():
        assert widgets['name'].text() and 'Rp' in widgets['cost'].text() or widgets['cost'].text() == 'Belum tersedia'
    shot(window, 'v3_05_hasil')
    page.replacement.setText('abc'); assert 'angka' in page.comparison_label.text()
    page.replacement.setText('10000000'); page.threshold.setText('50')
    assert 'ambangmu' in page.comparison_label.text()
    page.save_analysis()
    record = window.history.read_all()[0]
    assert record['category'] == 'Mac' and record['replacement_source'] == 'manual' and record['disclaimer'] and record['model_version']
    assert not page.has_unsaved()
    window.navigate('Log Analisis'); assert window.history_list.count() == 1
    window.history_list.setCurrentRow(0); assert 'Mac' in window.history_detail.toPlainText()
    shot(window, 'v3_06_log')
    window.navigate('Informasi Model'); assert 'data sintetis' in window.info_notes.text()
    shot(window, 'v3_07_info_model')
    window.navigate('Analisis'); page.new_diagnosis(); assert page.stages.currentIndex() == SETUP

def test_touchscreen_mac_note_shown(window):
    page = start(window, 'laptop', 'Mac')
    widgets = next(iter(page.model_cards.values()))
    page._fill_model_card(widgets, {'prediction': 'Touchscreen', 'probabilities': {'Touchscreen': 1.0}}, None)
    assert 'MacBook' in widgets['na'].text() and widgets['cost'].text() == 'Belum tersedia'

def test_diagnosis_stage_screens(window):
    page = start(window)
    for v in (1, 0, None, 1, 0): page.answer(v)
    QTest.qWait(400); shot(window, 'v3_04_diagnosis')

def test_unsaved_session_asks_before_leaving(window):
    page = start(window); page.answer(1)
    asked = []; page.ask = lambda *a, **k: asked.append(a[0]) or False
    window.navigate('Log Analisis')
    assert asked and window.current_page == 'Analisis'

DUMMY_SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 400" width="300" height="400"><rect width="300" height="400" fill="#00ff00"/></svg>'

def pixel(widget, x, y):
    return QColor(widget.grab().toImage().pixel(x, y))

def test_mascot_real_assets_cover_every_state(qt_app):
    widget = MascotWidget(); widget.resize(300, 400); widget.show()
    for state in MASCOT_STATES:
        widget.set_state(state); assert widget.uses_svg() and not widget.grab().isNull()

def test_mascot_without_assets_does_not_crash(qt_app, tmp_path):
    widget = MascotWidget(asset_dir=tmp_path)
    widget.resize(300, 400); widget.show()
    for state in MASCOT_STATES:
        widget.set_state(state); assert not widget.uses_svg() and not widget.grab().isNull()
    with pytest.raises(ValueError): widget.set_state('marah')

def test_mascot_dummy_svg_for_one_state_only(qt_app, tmp_path):
    (tmp_path / 'happy.svg').write_text(DUMMY_SVG)
    widget = MascotWidget(asset_dir=tmp_path); widget.resize(500, 400); widget.show()
    widget.set_state('happy'); assert widget.uses_svg()
    rect = widget.portrait_rect()
    assert abs(rect.width() / rect.height() - 0.75) < 1e-6
    assert pixel(widget, 250, 200).name() == '#00ff00'
    assert pixel(widget, 20, 200).name() != '#00ff00'
    assert pixel(widget, int(rect.left()) + 2, 200).name() == '#00ff00'
    widget.set_state('idle'); assert not widget.uses_svg()
    (tmp_path / 'worried.svg').write_text('bukan svg')
    widget = MascotWidget(asset_dir=tmp_path); widget.set_state('worried'); assert not widget.uses_svg() and not widget.grab().isNull()

def test_mascot_panel_hides_bubble_when_narrow(qt_app):
    from src.widgets import MascotPanel
    panel = MascotPanel(); panel.show()
    panel.resize(300, 600); assert not panel.bubble.isHidden()
    panel.setMinimumWidth(0)
    panel.resize(200, 600); QApplication.processEvents(); assert panel.bubble.isHidden()

def test_theme_tokens_in_sync_with_qss():
    qss = QSS.read_text(encoding='utf-8').lower()
    for name, value in COLORS.items(): assert value.lower() in qss, name


import random
from src.config import SOFT_LIMIT_QUESTIONS, SAME_ANSWER_LIMIT

@pytest.mark.parametrize('kind',['hp','laptop'])
@pytest.mark.parametrize('strategy',['yes','no','unknown','random'])
def test_question_flow_limits_no_duplicates_no_dead_end(kind, strategy):
    feats=DataService().feature_names(kind); rng=random.Random(5)
    for _ in range(3):
        q=Questionnaire(feats,kind); seen=[]
        while True:
            f=q.available()
            if f is None: break
            assert f not in seen; seen.append(f)
            value={'yes':1,'no':0,'unknown':None,'random':rng.choice([1,0,None])}[strategy]
            q.answer(f,value)
            assert len(q.asked_order)<=SOFT_LIMIT_QUESTIONS
        assert len(seen)==SOFT_LIMIT_QUESTIONS

def test_undo_restores_answers_and_queue_exactly_step_by_step():
    feats=DataService().feature_names('laptop'); q=Questionnaire(feats,'laptop'); rng=random.Random(11); states=[]
    for _ in range(12):
        states.append((dict(q.answers),list(q.asked_order),list(q.queue)))
        q.answer(q.available(),rng.choice([1,0,None]))
    for expected in reversed(states):
        assert q.undo() and (dict(q.answers),list(q.asked_order),list(q.queue))==expected
    assert not q.undo()

def test_input_frame_is_float_with_nan_for_skipped():
    feats=DataService().feature_names('hp'); q=Questionnaire(feats,'hp'); q.answer(feats[0],None); q.answer(feats[1],1); q.answer(feats[2],0)
    frame=q.input_frame()
    assert all(str(t)=='float64' for t in frame.dtypes) and np.isnan(frame.iloc[0][feats[0]])
    assert frame.iloc[0][feats[1]]==1.0 and frame.iloc[0][feats[2]]==0.0 and frame.isna().sum().sum()==len(feats)-2
    assert q.answered_count==2

def test_model_service_passes_nan_untouched_and_models_are_separate():
    svc=ModelService(); feats=DataService().feature_names('hp'); q=Questionnaire(feats,'hp')
    for f in feats[:6]: q.answer(f,None)
    result=svc.predict('hp',q.input_frame())
    bundle=svc.bundles['hp']['models']
    assert bundle['decision_tree'] is not bundle['naive_bayes'] and set(result)=={'decision_tree','naive_bayes'}
    for name in result: assert result[name]['prediction']==str(bundle[name].predict(q.input_frame())[0])

def test_workbook_has_ml_and_reference_sheets():
    sheets=pd.ExcelFile(WORKBOOK_PATH).sheet_names
    assert sheets==['HP_Diagnosis','Laptop_Diagnosis','HP_Repair_Cost','Laptop_Repair_Cost','HP_Market_Price','Laptop_Market_Price']
    for sheet,rows in (('HP_Diagnosis',2500),('Laptop_Diagnosis',2500)):
        assert len(pd.read_excel(WORKBOOK_PATH,sheet_name=sheet))==rows


def test_cost_chart_is_horizontal_and_skips_missing(qt_app):
    import pyqtgraph as pg
    from src.analysis_page import cost_chart, cost_items
    chart = cost_chart(cost_items({'decision_tree': 1_500_000, 'naive_bayes': None}, 3_000_000))
    assert isinstance(chart, pg.PlotWidget) and chart.getViewBox().yInverted()
    bars = [i for i in chart.getPlotItem().items if isinstance(i, pg.BarGraphItem)][0]
    assert list(bars.opts['width']) == [1.5, 3.0] and bars.opts['x0'] == 0
    assert not isinstance(cost_chart(cost_items({}, None)), pg.PlotWidget)

def test_accuracy_chart_two_series_from_metadata(qt_app):
    import pyqtgraph as pg
    from src.ui import accuracy_chart
    meta = ModelService().metadata('hp')
    chart = accuracy_chart(meta)
    assert len([i for i in chart.getPlotItem().items if isinstance(i, pg.BarGraphItem)]) == 2

def test_probability_list_shows_top_items_only(qt_app):
    from src.widgets import ProbabilityList
    widget = ProbabilityList('naive_bayes'); widget.show()
    widget.set_items([('A', 0.7), ('B', 0.3)])
    assert [r[0].text() for r in widget.rows if not r[0].isHidden()] == ['A', 'B'] and widget.rows[0][1].text() == '70%'
    assert widget.rows[2][2].isHidden()


from src.questionnaire import class_profile, PHASES
from src.config import INITIAL_QUESTIONS, DETAIL_QUESTIONS, TARGET_QUESTIONS

def _funnel(kind):
    svc = DataService(); return svc.feature_names(kind), svc.symptom_profile(kind)

def test_class_profile_is_smoothed_probability_per_class():
    X = pd.DataFrame({'a': [1, 1, 0, 0], 'b': [0, 0, 0, 1]}); prof = class_profile(X, ['x', 'x', 'y', 'y'])
    assert prof.loc['x', 'a'] == pytest.approx(3 / 4) and prof.loc['y', 'a'] == pytest.approx(1 / 4)
    assert prof.loc['y', 'b'] == pytest.approx(2 / 4) and ((prof > 0) & (prof < 1)).all().all()

@pytest.mark.parametrize('kind', ['hp', 'laptop'])
def test_funnel_phases_and_no_duplicates(kind):
    feats, prof = _funnel(kind); q = Questionnaire(feats, kind, prof)
    assert len(q.queue) == INITIAL_QUESTIONS and len(set(q.queue)) == INITIAL_QUESTIONS
    assert TARGET_QUESTIONS == INITIAL_QUESTIONS + DETAIL_QUESTIONS + 5
    seen, phases = [], []
    for _ in range(TARGET_QUESTIONS):
        phases.append(q.phase); f = q.available(); assert f not in seen; seen.append(f); q.answer(f, 0)
    assert phases == [PHASES[0]] * 5 + [PHASES[1]] * 10 + [PHASES[2]] * 5

@pytest.mark.parametrize('kind', ['hp', 'laptop'])
def test_funnel_narrows_according_to_answers_and_undo_is_exact(kind):
    feats, prof = _funnel(kind)
    def sixth(value):
        q = Questionnaire(feats, kind, prof)
        for _ in range(INITIAL_QUESTIONS): q.answer(q.available(), value)
        return q.available()
    assert sixth(1) != sixth(0)
    q = Questionnaire(feats, kind, prof); rng = random.Random(3); states = []
    for _ in range(14):
        states.append((dict(q.answers), list(q.asked_order), list(q.queue))); q.answer(q.available(), rng.choice([1, 0, None]))
    for expected in reversed(states):
        assert q.undo() and (dict(q.answers), list(q.asked_order), list(q.queue)) == expected

def test_funnel_detail_questions_target_leading_candidates():
    feats, prof = _funnel('laptop'); q = Questionnaire(feats, 'laptop', prof)
    row = prof.loc['Battery'] > 0.5 if 'Battery' in prof.index else prof.iloc[0] > 0.5
    target = 'Battery' if 'Battery' in prof.index else prof.index[0]
    for _ in range(20):
        f = q.available(); q.answer(f, int(row[f]))
    assert q.posterior()[list(prof.index).index(target)] == max(q.posterior())

@pytest.mark.parametrize('kind', ['hp', 'laptop'])
def test_funnel_truthful_answers_reach_useful_accuracy(kind):
    from sklearn.model_selection import train_test_split
    sheet = {'hp': 'HP_Diagnosis', 'laptop': 'Laptop_Diagnosis'}[kind]
    df = pd.read_excel(WORKBOOK_PATH, sheet_name=sheet); X, y = df.drop(columns=['Fault_Class']), df['Fault_Class'].astype(str)
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)
    prof = class_profile(Xtr, ytr); model = joblib.load(MODEL_FILES[kind])['models']['naive_bayes']; rows = []
    for r in Xte.iloc[:80].to_numpy(dtype=float):
        q = Questionnaire(list(X.columns), kind, prof)
        for _ in range(TARGET_QUESTIONS): f = q.available(); q.answer(f, int(r[list(X.columns).index(f)]))
        rows.append(q.input_frame().to_numpy()[0])
    assert (model.predict(pd.DataFrame(rows, columns=X.columns)) == yte.iloc[:80].to_numpy()).mean() >= 0.7

def test_result_blocker_rules():
    feats = DataService().feature_names('hp')
    def session(values):
        q = Questionnaire(feats, 'hp')
        for f, v in zip(feats, values): q.answer(f, v)
        return q
    assert 'minimal' in session([]).result_blocker()
    assert 'minimal' in session([1, 0, 1, 0]).result_blocker()
    assert 'Semua jawabanmu Ya' in session([1] * 8).result_blocker() and 'Semua jawabanmu Ya' in session([1] * 8 + [None]).result_blocker()
    assert 'Semua jawabanmu Tidak, jadi' in session([0] * 8).result_blocker()
    assert 'Tidak yakin' in session([None] * 8).result_blocker()
    assert session([1, 0, 0, 0, 0]).result_blocker() is None and session([1, 1, 1, 1, 0]).result_blocker() is None

@pytest.mark.parametrize('values', [[1] * 8, [0] * 8, [None] * 8])
def test_ui_refuses_degenerate_answers(window, values):
    page = start(window)
    for v in values: page.answer(v)
    assert not page.finish_button.isEnabled() and page.finish_hint.text()
    page.finish_diagnosis(); page.show_results()
    assert page.stages.currentIndex() == DIAGNOSIS and not page._results
    page.answer(1 if values[0] == 0 else 0)
    if values[0] is not None: assert page.finish_button.isEnabled() and not page.finish_hint.text()


def test_model_info_page_has_stats_chart_and_no_duplicate_table(window):
    window.navigate('Informasi Model')
    meta = window.models.metadata('hp')
    assert window.info_stats['features'].text() == str(len(meta['feature_names'])) and window.info_stats['classes'].text() == str(len(meta['class_names']))
    assert window.info_faults.text() and window.info_chart_host.count() == 2
    window.info_device.setCurrentIndex(window.info_device.findData('laptop'))
    assert window.info_stats['classes'].text() == str(len(window.models.metadata('laptop')['class_names']))
    shot(window, 'v3_07_info_model')


def test_reference_json_matches_workbook_cost_sheets():
    import json
    from src.config import REFERENCE_PATH
    data = json.loads(REFERENCE_PATH.read_text(encoding='utf-8'))
    assert set(data) == {'repair_cost', 'market_price'}
    for kind, sheet in (('hp', 'HP_Repair_Cost'), ('laptop', 'Laptop_Repair_Cost')):
        frame = pd.read_excel(WORKBOOK_PATH, sheet_name=sheet)
        assert [(r['category'], r['fault'], r['min'], r['max'], r['estimate']) for r in data['repair_cost'][kind]] == \
               [(r.Kategori, r.Fault_Class, r.Harga_Min, r.Harga_Max, r.Nilai_Tengah) for r in frame.itertuples()]
    assert all(r['price'] > 0 and r['category'] for kind in data['market_price'] for r in data['market_price'][kind])

def test_exporter_rows_and_category_from_spec():
    import export_json
    frame = pd.DataFrame([['Apple', 'iPhone 15', '128 GB, iOS', 15499000], ['Acer', 'X', 'Core 5, Windows', '9.999.500'], ['Apple', 'Air', 'Chip M5, macOS', 1]],
                         columns=['Brand', 'Seri', 'Spesifikasi', 'Harga'])
    rows = export_json.market_rows(frame)
    assert [r['category'] for r in rows] == ['iOS', 'Windows', 'Mac'] and rows[1]['price'] == 9999500

def test_market_options_follow_category_and_price_order():
    svc = DataService()
    for kind in ('hp', 'laptop'):
        for category in ({'hp': ['Android', 'iOS'], 'laptop': ['Windows', 'Mac']}[kind]):
            options = svc.market_options(kind, category)
            prices = [o['price'] for o in options]
            assert options and len(options) <= 3 and prices == sorted(prices) and options[0]['label'] == 'Termurah'
            assert all(any(r['category'] == category and f"{r['brand']} {r['series']}" == o['name'] for r in svc.market[kind]) for o in options)
    assert pick_market_options([], 'Android') == []
    one = pick_market_options([{'category': 'Mac', 'brand': 'A', 'series': 'B', 'spec': 'x', 'price': 5}], 'Mac')
    assert len(one) == 1

def test_missing_reference_file_does_not_break_diagnosis(tmp_path):
    svc = DataService(reference_path=tmp_path / 'tidak_ada.json')
    assert svc.costs == {} and svc.market_options('hp', 'Android') == [] and svc.cost_problems

def test_result_page_suggests_market_options_and_saves_choice(window):
    page = start(window, 'hp', 'iOS')
    for v in (1, 0, 1, 0, 0, 1): page.answer(v)
    page.show_results()
    buttons = page.market_group.buttons(); assert 1 <= len(buttons) <= 3 and not page.market_title.isHidden()
    buttons[0].click()
    option = page._market_choice
    assert page.replacement.text() == str(int(option['price'])) and buttons[0].isChecked() and 'dari harga pengganti' in page.comparison_label.text()
    page.replacement.setText('1234'); assert page._market_choice is None and not any(b.isChecked() for b in buttons)
    buttons[-1].click(); page.save_analysis()
    record = window.history.read_all()[0]
    assert record['replacement_source'] == 'market' and record['replacement_name'] == page._market_choice['name'] and record['replacement_price'] == page._market_choice['price']
    window.navigate('Log Analisis'); window.history_list.setCurrentRow(0)
    assert page._market_choice['name'] in window.history_detail.toPlainText()

@pytest.mark.parametrize('value', [1, 0, None])
def test_same_answer_spam_returns_to_setup(window, value):
    page = start(window); told = []; page.tell = lambda *a: told.append(a)
    for _ in range(SAME_ANSWER_LIMIT - 1): page.answer(value)
    assert page.stages.currentIndex() == DIAGNOSIS and not told
    page.answer(value)
    assert page.stages.currentIndex() == SETUP and page.session is None and len(told) == 1 and not page.has_unsaved()

def test_mixed_answers_are_not_treated_as_spam(window):
    page = start(window)
    for v in [1] * (SAME_ANSWER_LIMIT - 1) + [0, 1]: page.answer(v)
    assert page.stages.currentIndex() == DIAGNOSIS


def test_history_update_keeps_id_and_timestamp(tmp_path):
    hist = HistoryService(tmp_path / 'h.json')
    first = hist.add({'id': 'a', 'timestamp': 't0', 'x': 1})
    hist.add({'id': 'b', 'timestamp': 't1'})
    updated = hist.update('a', {'id': 'zzz', 'timestamp': 'baru', 'x': 2})
    assert updated['id'] == 'a' and updated['timestamp'] == 't0' and updated['x'] == 2 and updated['updated_at']
    assert [r['id'] for r in hist.read_all()] == ['a', 'b'] and hist.get('a')['x'] == 2
    assert hist.update('tidak-ada', {'x': 3}) is None and first['x'] == 1


def test_resume_from_log_continues_questions_and_updates_record(window):
    page = start(window)
    for v in (1, 0, 1, 0, 1, 0, 1, 0): page.answer(v)
    page.show_results()
    page.replacement.setText('3500000'); page.threshold.setText('40')
    page.save_analysis()
    saved = window.history.read_all()
    assert len(saved) == 1 and saved[0]['question_count'] == 8
    old_order = list(saved[0]['question_order'])
    window.navigate('Log Analisis')
    assert not window.resume_button.isEnabled()
    window.history_list.setCurrentRow(0)
    assert window.resume_button.isEnabled()
    window.resume_button.click()
    assert window.current_page == 'Analisis' and page.stages.currentIndex() == DIAGNOSIS
    assert page.session.asked_order == old_order and page.session.answered_count == 8
    assert page.chip.text() == 'HP · Android' and not page.has_unsaved()
    assert page._current is not None and page._current not in old_order
    for v in (1, 0, 0): page.answer(v)
    assert page.has_unsaved() and len(page.session.asked_order) == 11
    page.show_results()
    assert page.replacement.text() == '3500000' and page.threshold.text() == '40'
    assert page.save_button.text() == 'Perbarui analisis'
    page.save_analysis()
    rows = window.history.read_all()
    assert len(rows) == 1 and rows[0]['id'] == saved[0]['id'] and rows[0]['timestamp'] == saved[0]['timestamp']
    assert rows[0]['question_count'] == 11 and rows[0]['updated_at'] and rows[0]['replacement_price'] == 3500000
    assert 'Analisis diperbarui' in page.save_status.text() and not page.has_unsaved()
    window.navigate('Log Analisis'); window.history_list.setCurrentRow(0)
    assert 'Terakhir diperbarui' in window.history_detail.toHtml()
    page.new_diagnosis(); assert page.stages.currentIndex() == SETUP
    start(window); assert page._resume is None
    for v in (1, 0, 1, 0, 1, 0): page.answer(v)
    page.show_results(); assert page.save_button.text() == 'Simpan analisis'


def test_resume_refused_when_no_questions_left(window):
    page = start(window)
    features = list(page.session.feature_names)
    for _ in range(SOFT_LIMIT_QUESTIONS): page.answer(1 if page.session.answered_count % 2 else 0)
    page.show_results(); page.save_analysis()
    told = []
    page.tell = lambda title, text: told.append(title)
    window.navigate('Log Analisis'); window.history_list.setCurrentRow(0)
    page.new_diagnosis()
    window.resume_button.click()
    assert told == ['Tidak ada pertanyaan tersisa'] and window.current_page == 'Log Analisis'
    assert features
