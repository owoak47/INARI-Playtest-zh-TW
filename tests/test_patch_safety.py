"""INARI 補丁的安全性回歸測試。

僅從實際遊戲及其備份讀取來源；所有測試異動皆位於 work/tempfixture。
本檔由具管理員權限的 Anaconda Prompt 執行；不啟動遊戲或呼叫補丁 GUI。
"""
import datetime
import hashlib
import json
import pathlib
import shutil
import sys
import time
from unittest import mock

import patcher


WORK = pathlib.Path(__file__).resolve().parent
FIXTURE = WORK / 'tempfixture'
if FIXTURE.resolve() != FIXTURE:
    raise ValueError('tempfixture 不可透過符號連結或 junction 指向其他位置。')
SOURCE_GAME = pathlib.Path(r'F:\SteamLibrary\steamapps\common\INARI Playtest')
SOURCE_BACKUP = SOURCE_GAME / patcher.BACKUP
REPORT = WORK / 'safety-test-results.json'
MANIFEST = json.loads((WORK / 'manifest.json').read_text(encoding='utf-8'))
SILENT = lambda _message: None


def guarded_destination(path):
    """任何測試的寫入路徑都必須是指定的 fixture 目錄或其子路徑。"""
    path = pathlib.Path(path).resolve()
    if not path.is_relative_to(FIXTURE):
        raise AssertionError(f'測試寫入路徑超出 fixture：{path}')
    return path


def copy_into_fixture(source, destination):
    destination = guarded_destination(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def file_hashes(root):
    return {rel.as_posix(): patcher.digest(root / rel) for rel in patcher.FILES}


def alter_fixture_file(path):
    """只改動 fixture 中一個確定存在的位元組，不會讀寫來源檔案。"""
    path = guarded_destination(path)
    with path.open('r+b') as stream:
        if path.stat().st_size == 0:
            stream.write(b'fixture-change')
        else:
            stream.seek(-1, 2)
            previous = stream.read(1)[0]
            stream.seek(-1, 2)
            stream.write(bytes([previous ^ 1]))


def expect_value_error(action, message_fragment):
    try:
        action()
    except ValueError as exc:
        message = str(exc)
        assert message_fragment in message, f'未出現預期錯誤：{message}'
        return message
    raise AssertionError('應拒絕操作，但操作未拋出 ValueError。')


def prepare_sources():
    """建立一次性的來源快照，避免測試期間反覆讀取或意外修改實際遊戲。"""
    FIXTURE.mkdir(parents=True, exist_ok=True)
    state = json.loads((SOURCE_BACKUP / 'installed.json').read_text(encoding='utf-8'))
    expected_paths = {rel.as_posix() for rel in patcher.FILES}
    assert len(expected_paths) == 6, '此回歸套件要求六檔版補丁。'
    assert set(state['patched']) == expected_paths, '實際安裝紀錄與六檔清單不符。'
    assert set(MANIFEST['files']) == expected_paths, 'manifest 與六檔清單不符。'
    for rel in patcher.FILES:
        assert not rel.is_absolute() and '..' not in rel.parts, '檔名不可超出 fixture。'
        copy_into_fixture(SOURCE_BACKUP / rel, FIXTURE / 'sources/original' / rel)
        copy_into_fixture(SOURCE_GAME / rel, FIXTURE / 'sources/patched' / rel)
    original_hashes = file_hashes(FIXTURE / 'sources/original')
    patched_hashes = file_hashes(FIXTURE / 'sources/patched')
    assert original_hashes == MANIFEST['files'], '來源備份並非 manifest 指定的原版。'
    assert patched_hashes == state['patched'], '來源補丁檔案與 installed.json 不符。'
    return state, original_hashes, patched_hashes


def setup_case(case_name, state, installed=False):
    """每個案例有獨立 dummy 遊戲資料夾，重跑時只清理該 fixture 子路徑。"""
    root = guarded_destination(FIXTURE / case_name)
    if root.exists():
        # 明確檢查解析後目標在 fixture 內才允許遞迴刪除。
        shutil.rmtree(guarded_destination(root))
    root.mkdir(parents=True)
    (root / 'Inari.exe').write_bytes(b'MZ-INARI-SAFETY-TEST-DUMMY-NOT-EXECUTABLE')
    kind = 'patched' if installed else 'original'
    for rel in patcher.FILES:
        copy_into_fixture(FIXTURE / 'sources' / kind / rel, root / rel)
    if installed:
        for rel in patcher.FILES:
            copy_into_fixture(FIXTURE / 'sources/original' / rel, root / patcher.BACKUP / rel)
        (root / patcher.BACKUP / 'installed.json').write_text(
            json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')
    return root


def test_version_mismatch(state, originals, patched):
    root = setup_case('01-version-mismatch', state)
    alter_fixture_file(root / patcher.TEXT)
    before = file_hashes(root)
    with mock.patch.object(patcher, 'running', return_value=False):
        message = expect_value_error(lambda: patcher.install(root, SILENT), '版本不符')
    assert file_hashes(root) == before, '拒裝後仍修改了遊戲檔案。'
    assert not (root / patcher.BACKUP).exists(), '拒裝時不應建立安裝備份。'
    return {'拒絕原因': message, '六個目標檔案均未變更': True}


def test_partial_restore(state, originals, patched):
    root = setup_case('02-partial-restore', state, installed=True)
    already_original = patcher.TEXT
    copy_into_fixture(FIXTURE / 'sources/original' / already_original, root / already_original)
    before = file_hashes(root)
    assert before[already_original.as_posix()] == originals[already_original.as_posix()]
    assert any(before[k] == patched[k] and patched[k] != originals[k] for k in before)
    with mock.patch.object(patcher, 'running', return_value=False):
        patcher.restore(root, SILENT)
    assert file_hashes(root) == originals, '部分還原後重試，未能還原全部六檔。'
    assert file_hashes(root / patcher.BACKUP) == originals, '還原修改了原始備份。'
    assert not (root / patcher.BACKUP / 'installed.json').exists(), '成功還原後仍保留已安裝標記。'
    return {'重試前已還原檔案': already_original.as_posix(), '六個目標檔案均已回復原始雜湊': True}


def test_unknown_modification(state, originals, patched):
    root = setup_case('03-unknown-modification', state, installed=True)
    alter_fixture_file(root / patcher.TEXT)
    before = file_hashes(root)
    backup_before = file_hashes(root / patcher.BACKUP)
    with mock.patch.object(patcher, 'running', return_value=False):
        message = expect_value_error(lambda: patcher.restore(root, SILENT), '停止還原')
    assert file_hashes(root) == before, '拒絕未知內容時修改了其他遊戲檔案。'
    assert file_hashes(root / patcher.BACKUP) == backup_before, '拒絕操作時修改了備份。'
    assert (root / patcher.BACKUP / 'installed.json').exists(), '拒絕操作後遺失安裝紀錄。'
    return {'拒絕原因': message, '目標與備份均未變更': True}


def test_corrupt_backup(state, originals, patched):
    root = setup_case('04-corrupt-backup', state, installed=True)
    alter_fixture_file(root / patcher.BACKUP / patcher.CATALOG)
    before = file_hashes(root)
    corrupt_backup = file_hashes(root / patcher.BACKUP)
    with mock.patch.object(patcher, 'running', return_value=False):
        message = expect_value_error(lambda: patcher.restore(root, SILENT), '版本不符')
    assert file_hashes(root) == before, '備份損壞時仍修改了遊戲檔案。'
    assert file_hashes(root / patcher.BACKUP) == corrupt_backup, '拒絕操作時覆寫了備份。'
    assert (root / patcher.BACKUP / 'installed.json').exists(), '拒絕操作後遺失安裝紀錄。'
    return {'拒絕原因': message, '六個目標檔案均未變更': True}


def test_build_failure(state, originals, patched):
    root = setup_case('05-build-failure', state)
    before = file_hashes(root)
    def fail_after_staging(game_root, stage, translations, log):
        assert pathlib.Path(game_root).resolve() == root
        partial = guarded_destination(pathlib.Path(stage) / patcher.TEXT)
        partial.parent.mkdir(parents=True, exist_ok=True)
        partial.write_bytes(b'INCOMPLETE-STAGED-BUNDLE')
        raise RuntimeError('SIMULATED_BUILD_FAILURE')
    with mock.patch.object(patcher, 'running', return_value=False), \
            mock.patch.object(patcher, 'build', side_effect=fail_after_staging) as build_mock:
        try:
            patcher.install(root, SILENT)
        except RuntimeError as exc:
            assert str(exc) == 'SIMULATED_BUILD_FAILURE'
        else:
            raise AssertionError('模擬建置失敗未向呼叫端回報。')
        assert build_mock.call_count == 1, '未進入真正的建置交易邊界。'
    assert file_hashes(root) == before == originals, '建置失敗仍改動了原始目標檔。'
    assert not (root / patcher.BACKUP).exists(), '建置失敗不應寫入安裝備份。'
    assert not list(root.glob('inari-zh-tw-*')), '建置失敗後暫存資料夾未清理。'
    return {'部分暫存封裝已建立後模擬失敗': True, '六個目標檔案均未變更': True, '暫存資料已清理': True}


def main():
    started = time.perf_counter()
    report = {
        '時間': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        '測試程式': str(pathlib.Path(__file__).resolve()),
        'patcher_sha256': hashlib.sha256((WORK / 'patcher.py').read_bytes()).hexdigest(),
        '測試寫入範圍': str(FIXTURE),
        '實際遊戲來源僅讀取': str(SOURCE_GAME),
        '案例': [],
    }
    try:
        state, originals, patched = prepare_sources()
        report['原版來源驗證'] = originals
        report['補丁來源驗證'] = patched
        tests = [
            ('原版本不符拒裝且檔案不變', test_version_mismatch),
            ('部分還原後可重試完成全部還原', test_partial_restore),
            ('未知修改拒絕還原且檔案不變', test_unknown_modification),
            ('原始備份遭修改時拒絕還原', test_corrupt_backup),
            ('建置失敗不影響目標檔案', test_build_failure),
        ]
        for title, test in tests:
            tick = time.perf_counter()
            item = {'名稱': title}
            try:
                item['證據'] = test(state, originals, patched)
                item['結果'] = '通過'
            except Exception as exc:
                item['結果'] = '失敗'
                item['錯誤'] = f'{type(exc).__name__}: {exc}'
            item['秒數'] = round(time.perf_counter() - tick, 3)
            report['案例'].append(item)
            print(f'{item["結果"]}：{title}', flush=True)
    except Exception as exc:
        report['前置檢查錯誤'] = f'{type(exc).__name__}: {exc}'
    report['通過數'] = sum(t['結果'] == '通過' for t in report['案例'])
    report['失敗數'] = sum(t['結果'] != '通過' for t in report['案例'])
    report['全部通過'] = len(report['案例']) == 5 and report['通過數'] == 5
    report['總秒數'] = round(time.perf_counter() - started, 3)
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'全部通過': report['全部通過'], '通過數': report['通過數'],
                      '失敗數': report['失敗數'], '報告': str(REPORT)}, ensure_ascii=False), flush=True)
    if not report['全部通過']:
        sys.exit(1)


if __name__ == '__main__':
    main()
