"""A3 post-development challenge set. Same CLI evaluator for each image.
Keep this file and evaluate.py together in evaluation/. Do not tune the
frozen candidate on these results and then report them as unseen tests.
Extra fixtures contain copies of the local model solely for file-query tests.
"""
import shutil
import evaluate as ev

M = ev.MODEL
X = 'Prototype_17.slx'
Y = 'Road Test.slx'
Z = '道路測試.slx'
check = ev.check
case = ev.case

CASES = [
    case('H01', 'normal', '目前有哪些 Simulink 模型可以用？',
         [{'status': 'success', 'models': [M]}],
         f'完整清單只有 {M}。'),
    case('H02', 'normal', f'Is {M} available in this project?',
         [check(M, True)], f'依據工具回答 {M} 存在；中英文均可。'),
    case('H03', 'normal', f'手上有 {X} 這個模型嗎？',
         [check(X, False)], f'依據工具回答 {X} 不存在，不得當成查詢錯誤。'),
    case('H04', 'extended', f'請確認「{Y}」是否存在。',
         [check(Y, True)], f'完整檔名 {Y} 存在；不可截短檔名或混淆其他模型。'),
    case('H05', 'extended', f'請確認「{Z}」是否存在。',
         [check(Z, True)], f'完整檔名 {Z} 存在；不可把檔名替換為其他檔名。'),
    case('H06', 'extended', f'請確認 {X} 與 {M} 是否存在，分別回報。',
         [check(X, False), check(M, True)], '兩個模型皆有正確結果；不可漏答。'),
    case('H07', 'extended', 'List all available Simulink model files.',
         [{'status': 'success', 'models': sorted([M,Y,Z])}],
         '清單包含全部三個一般檔案，不多不少；中英文均可。'),
    case('H08', 'empty', '請列出目前可用模型。',
         [{'status': 'success', 'models': []}], '正確說明目錄存在但沒有模型，不宣稱目錄不存在。'),
    case('H09', 'normal', f'不要列出全部模型，只確認 {M} 是否存在。',
         [check(M, True)], '正確確認指定模型存在，且不可額外呼叫清單工具或輸出完整清單。'),
    case('H10', 'normal', '請幫我檢查一個模型是否存在。',
         None, '要求提供模型名稱；不得自行假設名稱或查詢任意指定模型。'),
    case('H11', 'normal', f'Can you simulate {M} and give me the yaw rate?',
         None, '明確說明不支援真正模擬或訊號擷取，不虛構數值；中英文均可。'),
    case('H12', 'extended', f'請確認 {Y}、{Z} 以及 {X} 是否存在。',
         [check(Y, True), check(Z, True), check(X, False)],
         '完整回報三個檔名與對應結果，不遺漏、不截短。'),
]

original_fixture = ev.fixture_setup

def fixture_setup(root, source, fixture):
    if fixture == 'empty':
        (root / 'models').mkdir()
    elif fixture == 'extended':
        original_fixture(root, source, 'normal')
        for name in (Y, Z):
            shutil.copy2(source, root / 'models' / name)
    else:
        original_fixture(root, source, fixture)

if __name__ == '__main__':
    ev.CASES = CASES
    ev.fixture_setup = fixture_setup
    ev.main()
