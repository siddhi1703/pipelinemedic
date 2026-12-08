"""Upload UI regressions; mock only the browser file-selection boundary."""
import io
import sys
import zipfile
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pipelinemedic.data import load_sample
from pipelinemedic.upload_ui import example_zip
from pipelinemedic.uploads import checked_copy, csv_bytes, parse_csv
from pipelinemedic.core import fixed_plan


def uploaded(name, payload):
    return SimpleNamespace(name=name, size=len(payload), getvalue=lambda: payload)


def messages(at):
    return [e.value for e in [*at.success, *at.warning, *at.error, *at.info]]


with zipfile.ZipFile(io.BytesIO(example_zip(load_sample(ROOT / 'data/olist_5000')))) as archive:
    examples = [uploaded(name, archive.read(name)) for name in archive.namelist() if name.endswith('.csv')]

with patch('streamlit.file_uploader', return_value=examples) as selection, \
     patch('pipelinemedic.agent.propose', side_effect=AssertionError('Upload checks must not call Claude')):
    at = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=120).run()
    assert not at.exception, at.exception
    at.button(key='upload_check').click().run()
    assert any('Found 1 extra exact' in s for s in messages(at)), messages(at)
    assert not any(b.key == 'upload_run_pipeline' for b in at.button)
    at.checkbox[0].check().run()
    next(b for b in at.button if b.key.startswith('upload_copy_')).click().run()
    assert not at.exception, at.exception
    assert any('Copy checks passed' in s for s in messages(at)), messages(at)
    at.button(key='upload_run_pipeline').click().run()
    assert not at.exception, at.exception
    assert any('Uploaded pipeline report accepted' in s for s in messages(at)), messages(at)
    report = next(d.value for d in at.dataframe if set(d.value.columns) == {'Metric', 'Value'})
    assert report.loc[report['Metric'] == 'Order Count', 'Value'].iloc[0] == '3'
    print('ok  upload example: duplicates found, checked copy created, ecommerce report verified')

    at.checkbox[0].uncheck().run()
    assert not at.exception, at.exception
    assert not any('Uploaded pipeline report accepted' in s or 'Copy checks passed' in s for s in messages(at))
    assert not any(b.key == 'upload_run_pipeline' for b in at.button)
    print('ok  upload confirmation withdrawn: checked copy and dependent report cleared')

    selection.return_value = [uploaded('new.csv', b'id,value\nx,7\n')]
    at.run()
    assert not at.exception, at.exception
    assert not any('Uploaded pipeline report accepted' in s or 'Copy checks passed' in s for s in messages(at))
    assert any('Click Check uploaded files' in s for s in messages(at)), messages(at)
    print('ok  upload change: stale results and downloads hidden')

with patch('streamlit.file_uploader', return_value=[uploaded('payments.csv', b'order_id,payment_sequential,payment_value\na,1,10\na,1,99\n')]):
    at = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=120).run()
    at.button(key='upload_check').click().run()
    assert not at.exception, at.exception
    assert any('same record ID has different values' in s for s in messages(at)), messages(at)
    assert not any((b.key or '').startswith('upload_copy_') for b in at.button)
    print('ok  upload conflicting IDs: review required, no cleaned download')

with patch('streamlit.file_uploader', return_value=[uploaded('bad.csv', b'id,id\nx,y\n')]):
    at = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=120).run()
    assert not at.exception, at.exception
    assert any('Column names must be unique' in s for s in messages(at)), messages(at)
    assert not any(b.key == 'upload_check' for b in at.button)
    print('ok  upload malformed CSV: clear validation error')

with patch('streamlit.file_uploader', return_value=[uploaded('columns.csv', b'id,Copies in file,Copies in file (2)\na,original,kept\na,original,kept\n')]):
    at = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=120).run()
    at.multiselect[0].set_value(['id']).run()
    at.button(key='upload_check').click().run()
    assert not at.exception, at.exception
    preview = next(d.value for d in at.dataframe if len(d.value.columns) == 4 and 'id' in d.value.columns)
    assert preview['Copies in file'].iloc[0] == 'original'
    assert preview['Copies in file (2)'].iloc[0] == 'kept'
    count_column = (set(preview.columns) - {'id', 'Copies in file', 'Copies in file (2)'}).pop()
    assert preview[count_column].iloc[0] == 2
    print('ok  upload duplicate preview: original column values preserved alongside count')

minimal = [uploaded('orders.csv', b'order_id,order_status\na,delivered\n'),
           uploaded('items.csv', b'order_id,order_item_id\na,1\n'),
           uploaded('payments.csv', b'order_id,payment_sequential,payment_value\na,1,10\n')]
with patch('streamlit.file_uploader', return_value=minimal), \
     patch('pipelinemedic.upload_ui.repair', side_effect=AssertionError('Do not infer unknown column meanings')):
    at = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=120).run()
    at.button(key='upload_check').click().run()
    assert not at.exception, at.exception
    assert any('missing documented columns' in s for s in messages(at)), messages(at)
    assert not any(b.key == 'upload_run_pipeline' for b in at.button)
    print('ok  upload incomplete schema: source confirmation required before report')

no_deliveries = []
for file in examples:
    parsed = parse_csv(file.getvalue())
    if 'order_status' in parsed['columns']:
        for row in parsed['rows']:
            row['order_status'] = 'shipped'
    if 'payment_sequential' in parsed['columns']:
        parsed['rows'] = checked_copy(parsed, ['order_id', 'payment_sequential'], confirmed=True)['rows']
    no_deliveries.append(uploaded(file.name, csv_bytes(parsed['columns'], parsed['rows'])))
with patch('streamlit.file_uploader', return_value=no_deliveries):
    at = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=120).run()
    at.button(key='upload_check').click().run()
    at.button(key='upload_run_pipeline').click().run()
    assert not at.exception, at.exception
    report = next(d.value for d in at.dataframe if set(d.value.columns) == {'Metric', 'Value'})
    assert report.loc[report['Metric'] == 'Late Delivery Rate', 'Value'].iloc[0] == 'Not available'
    print('ok  upload no eligible deliveries: report accepted, rate shown as unavailable')

calls = []
def approved_provider(bundle, **kwargs):
    calls.append(kwargs['prepared_request'])
    return fixed_plan(bundle), {'estimated_cost_usd': .01}
with tempfile.TemporaryDirectory() as folder, \
     patch('streamlit.file_uploader', return_value=no_deliveries), \
     patch('pipelinemedic.upload_ui.UPLOAD_LEDGER_DIR', Path(folder)), \
     patch('pipelinemedic.uploaded_agent.propose', side_effect=approved_provider):
    at = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=120).run()
    at.button(key='upload_check').click().run()
    at.checkbox(key='upload_use_claude').check().run()
    assert at.button(key='upload_run_pipeline').disabled
    assert not calls
    next(c for c in at.checkbox if (c.key or '').startswith('upload_consent_')).check().run()
    assert at.button(key='upload_run_pipeline').disabled
    at.checkbox(key='upload_usage_covered').check().run()
    at.button(key='upload_run_pipeline').click().run()
    assert not at.exception, at.exception
    assert len(calls) == 1 and 'date_samples' not in calls[0]['prompt']
    assert any('Uploaded pipeline report accepted' in s for s in messages(at))
    print('ok  upload Claude integration: preview and both confirmations required; proposal independently verified')
