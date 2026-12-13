# shytbburmabbur v1.0.0 / 产品版本 1.0.1

**古彝文手写图收集软件**（仅限非商用）  
版权：泸沽实验三班  
与 **bburmabbur**（凉山规范彝文）互不影响。

## 功能要点
- 仅古彝文：字表来自 `fonts/` 中两个古彝文字体的字符集
- 分卷字体：`engenu.zip.00` / `.01` / `.02` 放入 `fonts/` 后由 CI 合并解压
- 手写采集、多图、分组、颜色档位、进度 ZIP、归一化坐标防位移
- 不提供手写造 TTF；虚影使用 fonts 内古彝文字体

## 构建
```powershell
python scripts/prepare_fonts.py
pip install -r requirements.txt
python main.py
python build_exe.py
```

GitHub Actions：`.github/workflows/build-windows.yml` → 产物 `shytbburmabbur_v1.0.0.exe`
