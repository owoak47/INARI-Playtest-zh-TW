# 執行與建置

工具使用 Python 3.12 與 `UnityPy==1.25.4`。以下指令在**具系統管理員權限的 Anaconda Prompt** 執行，並使用獨立環境。

## 準備環境

```bat
conda create -n inari-zh-tw-build python=3.12 -y
conda activate inari-zh-tw-build
cd /d "補丁原始碼資料夾"
python -m pip install -r requirements.txt
```

將最後一行的執行結果確認為成功後，再繼續。遊戲版本必須符合 `manifest.json` 的原始檔案 SHA-256。

## 從原始碼執行

開啟圖形介面：

```bat
python patcher.py
```

命令列安裝、檢查及還原：

```bat
python patcher.py --game-dir "F:\SteamLibrary\steamapps\common\INARI Playtest" --install
python patcher.py --game-dir "F:\SteamLibrary\steamapps\common\INARI Playtest" --verify
python patcher.py --game-dir "F:\SteamLibrary\steamapps\common\INARI Playtest" --restore
```

請將範例路徑換成自己的遊戲目錄，且操作前必須關閉遊戲。安裝會在本機讀取原遊戲資源、套用譯文及字型設定，並保留原檔備份。它不會從 GitHub 下載完整遊戲資源。

## 建置 Windows 執行檔

```bat
python -m pip install pyinstaller==6.22.3
python -m PyInstaller --noconfirm --clean --onefile --name INARI-zh-TW --collect-data UnityPy --collect-data tpk_ar --exclude-module UnityPy.export --exclude-module fmod_toolkit --exclude-module pyfmodex --exclude-module etcpak --exclude-module astc_encoder --exclude-module texture2ddecoder --add-data "translations.json;." --add-data "manifest.json;." patcher.py
```

完成後，執行檔位於 `dist\INARI-zh-TW.exe`。此工具只處理文字及字型參照；打包時排除不需要的音訊、圖片匯出模組。請勿排除 `PIL`，因 UnityPy 載入類別時仍會匯入該套件。

發布檔案應包含執行檔、安裝說明、授權與相依套件聲明，並提供下載檔案的 SHA-256。不要附上原遊戲的 `data.unity3d`、AssetBundle、備份或存檔。

## 發布前檢查

- 將每個語言表的索引與原版比對，確認譯文保留原有變數、按鍵代碼及特效標記。
- 用實際打包的執行檔完成安裝、檢查、還原與再次安裝。
- 確認所有還原檔案的 SHA-256 與 `manifest.json` 完全相同。
- 以一般使用者權限啟動遊戲，確認檔案權限正常，並檢查選單、教學及對話中文字型。
- 確認不相容的遊戲檔案會被拒絕，不會覆寫遊戲更新或其他模組。

遊戲內最終驗證尚在進行，請於發布前將實際結果補入 README 與版本說明。
