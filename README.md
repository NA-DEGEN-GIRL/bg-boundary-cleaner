# Boundary Cleaner

Boundary Cleaner는 Windows에서 혼자 가볍게 쓰기 위한 배경 투명화 도구입니다. 이미지를 열거나 끌어다 놓은 뒤, AI 배경 제거 또는 단색 배경 제거를 적용하고 경계 보정값을 조절해 투명 PNG로 저장할 수 있습니다.

윈도우 그림판의 배경 제거처럼 빠르게 쓰되, 경계가 지저분하게 남는 문제를 줄이기 위해 threshold, feather, expand/contract, cleanup, spill reduction 같은 핵심 조정값을 직접 만질 수 있게 만든 앱입니다.

## 주요 기능

- 드래그 앤 드롭으로 이미지 열기
- AI 배경 제거와 단색 배경 제거 지원
- AI 모델 선택: `silueta`, `u2net`, `isnet-general-use`, `isnet-anime`
- 단색 배경 제거용 색상 선택 버튼과 스포이드
- 경계 보정 슬라이더: threshold, feather, expand, cleanup, spill
- 원본/결과 미리보기
- 체커보드, 흰색, 검정, 초록 배경 미리보기
- `Ctrl + 마우스 휠` 확대/축소
- 미리보기 위에서 마우스 왼쪽 버튼으로 드래그해 이미지 이동
- 경계 보정 항목에 마우스를 올리면 설명 툴팁 표시
- 큰 이미지는 미리보기용 해상도로 빠르게 조정하고, 저장할 때 원본 해상도로 최종 렌더링
- 원본은 그대로 두고 `{원본이름}_transparent.png` 형태로 투명 PNG 저장

## 빠른 실행

Python v1 빌드 실행 파일:

```powershell
D:\#Programming\bg-boundary-cleaner\dist\BoundaryCleaner.exe
```

Rust/Tauri v2 브랜치에서 직접 빌드한 실행 파일:

```powershell
D:\#Programming\bg-boundary-cleaner\src-tauri\target\release\boundary-cleaner.exe
```

v2 설치 파일은 빌드 후 아래 폴더에 만들어집니다.

```powershell
D:\#Programming\bg-boundary-cleaner\src-tauri\target\release\bundle
```

처음 실행 후 AI 배경 제거를 사용할 때는 모델 파일을 다운로드해야 하므로 인터넷 연결이 필요합니다. 한 번 받은 모델은 로컬에 캐시되고, 이후에는 같은 모델을 오프라인으로 사용할 수 있습니다.

모델 캐시 위치:

```powershell
%LOCALAPPDATA%\BoundaryCleaner\models
```

## 기본 사용법

1. `BoundaryCleaner.exe`를 실행합니다.
2. 이미지를 창에 드래그하거나 `열기` 버튼으로 불러옵니다.
3. `AI 배경 제거` 또는 `단색 배경 제거` 모드를 선택합니다.
4. `배경 제거` 버튼을 누릅니다.
5. 결과를 보면서 경계 보정 슬라이더를 조절합니다.
6. `PNG 저장` 버튼으로 투명 배경 이미지를 저장합니다.

## 모드 설명

### AI 배경 제거

AI가 이미지의 주 피사체를 감지해 배경을 제거합니다. 제품 사진, 인물, 일반 사물 사진처럼 배경색이 단순하지 않은 이미지에 적합합니다.

모델 선택 기준:

- `silueta`: 기본값입니다. 상대적으로 가볍고 빠르게 쓰기 좋습니다.
- `u2net`: 범용 모델입니다. 더 안정적인 결과가 필요할 때 시도해볼 만합니다.
- `isnet-general-use`: 일반 이미지에서 경계 품질을 비교해보고 싶을 때 좋습니다.
- `isnet-anime`: 일러스트나 애니메이션풍 이미지에 적합합니다.

AI 처리는 `onnxruntime` CPU 모드로 실행됩니다. 큰 이미지는 시간이 걸릴 수 있지만, UI가 멈추지 않도록 백그라운드 스레드에서 처리합니다. 같은 이미지와 같은 모델 조합은 마스크를 캐시하므로, 슬라이더 조정만 할 때는 AI를 다시 실행하지 않습니다.

### 단색 배경 제거

흰색, 검정, 녹색 스크린, 단순한 제품 배경처럼 배경색이 일정한 이미지에 적합합니다.

사용 팁:

- `스포이드`를 누른 뒤 원본 이미지의 배경색을 클릭하면 제거할 색이 설정됩니다.
- `Tolerance`는 선택한 색과 얼마나 비슷한 색까지 투명하게 만들지 정합니다.
- `Softness`는 색 경계를 얼마나 부드럽게 처리할지 정합니다.
- 배경색이 균일하면 AI보다 빠르고 깔끔한 결과가 나올 수 있습니다.

## 경계 보정값

각 항목 위에 마우스를 올리면 앱 안에서도 간단한 설명을 볼 수 있습니다.

- `Threshold`: 약하게 남은 반투명 배경을 더 강하게 제거합니다.
- `Feather`: 경계를 부드럽게 흐립니다. 너무 높이면 피사체가 흐릿해질 수 있습니다.
- `Expand`: 양수는 마스크를 바깥으로 키우고, 음수는 안쪽으로 줄입니다.
- `Cleanup`: 작은 노이즈나 구멍을 정리합니다.
- `Spill`: 배경색이 피사체 가장자리에 묻은 느낌을 줄입니다.

권장 조정 순서:

1. 배경이 남으면 `Threshold`를 조금 올립니다.
2. 테두리가 거칠면 `Feather`를 1~3 정도로 조절합니다.
3. 피사체 가장자리가 잘려 보이면 `Expand`를 올리고, 배경 테두리가 남으면 낮춥니다.
4. 색 번짐이 보이면 `Spill`을 올립니다.

## 확대/축소와 미리보기

- `Zoom` 슬라이더로 원본과 결과를 동시에 확대/축소합니다.
- 미리보기 이미지 위에서 `Ctrl + 마우스 휠`을 사용해도 같은 방식으로 확대/축소됩니다.
- 확대된 이미지는 미리보기 위에서 마우스 왼쪽 버튼으로 잡고 드래그해 이동할 수 있습니다.
- 배경 보기 옵션을 바꾸면 투명 영역과 경계 품질을 더 쉽게 확인할 수 있습니다.
- 초록 배경은 밝은 피사체의 흰 테두리나 색 번짐을 확인할 때 유용합니다.
- 큰 이미지는 조작 반응성을 위해 미리보기 화면에서 축소본을 사용합니다. 저장 버튼을 누르면 원본 해상도로 다시 계산해 PNG를 만듭니다.

## 개발 환경

이 저장소에는 두 구현이 있습니다.

- `main`: Python 3.13 + PySide6 기반 v1입니다.
- `v2-rust-native`: Rust + Tauri 기반 v2입니다. Python 런타임을 빼서 첫 실행과 배포 크기를 줄이는 방향입니다.

### Python v1

- Windows x64
- Python 3.13
- `uv`

의존성 설치:

```powershell
uv sync --extra dev
```

개발 모드 실행:

```powershell
uv run boundary-cleaner
```

테스트:

```powershell
uv run --no-sync pytest
```

### Rust/Tauri v2

필요한 런타임:

- Windows x64
- Rust toolchain
- Node.js 22 이상
- npm

의존성 설치:

```powershell
npm install
```

프론트엔드와 Rust 타입 체크:

```powershell
npm run check
```

Rust 단위 테스트:

```powershell
cd src-tauri
cargo test
```

개발 모드 실행:

```powershell
npm run tauri:dev
```

릴리스 빌드:

```powershell
npm run tauri:build
```

또는 PowerShell 스크립트:

```powershell
.\scripts\build-v2.ps1
```

## EXE 빌드

### Python v1 단일 파일 EXE

```powershell
.\scripts\build.ps1
```

빌드 결과:

```powershell
dist\BoundaryCleaner.exe
```

빌드 스크립트는 PyInstaller를 사용해 `--onefile --windowed` 형태의 단일 실행 파일을 만듭니다. AI 모델 파일은 EXE에 포함하지 않습니다. 모델까지 포함하면 실행 파일이 매우 커지고 모델 교체가 불편해지기 때문에, 첫 AI 사용 시 로컬 캐시로 내려받는 방식을 사용합니다.

빠른 실행용 폴더 빌드:

```powershell
.\scripts\build-fast.ps1
```

빌드 결과:

```powershell
dist\BoundaryCleanerFolder\BoundaryCleaner.exe
```

`--onefile` 빌드는 실행할 때 내부 파일을 임시 폴더에 풀어야 하므로 첫 로딩이 느릴 수 있습니다. 자주 쓸 때는 폴더 빌드가 더 빠르게 뜹니다. 폴더 전체를 같이 보관해야 하지만, 압축 해제 단계가 없어 체감 실행 속도는 더 좋습니다.

앱은 시작 속도와 빌드 크기를 줄이기 위해 `rembg`와 OpenCV를 직접 번들하지 않습니다. AI 모델은 `onnxruntime`으로 직접 실행하고, 단색 제거와 경계 보정은 Pillow/NumPy 기반으로 처리합니다.

### Rust/Tauri v2 빌드

```powershell
npm run tauri:build
```

빌드 결과 예시:

```powershell
src-tauri\target\release\boundary-cleaner.exe
src-tauri\target\release\bundle\msi\Boundary Cleaner_0.2.0_x64_en-US.msi
src-tauri\target\release\bundle\nsis\Boundary Cleaner_0.2.0_x64-setup.exe
```

v2는 UI를 Tauri/WebView2로 띄우고, 단색 제거와 경계 보정은 Rust에서 직접 처리합니다. AI는 Python/rembg를 거치지 않고 ONNX Runtime을 Rust에서 직접 호출합니다. 모델 파일은 v1과 동일하게 EXE에 포함하지 않고 첫 사용 시 `%LOCALAPPDATA%\BoundaryCleaner\models`에 캐시합니다.

현재 v2 빌드 확인값:

- 앱 실행 파일: 약 24 MB
- NSIS 설치 파일: 약 6 MB
- MSI 설치 파일: 약 18 MB

빌드 출력 크기는 Rust/ONNX Runtime 버전과 Tauri 번들러 설정에 따라 달라질 수 있습니다.

## 보안 및 개인정보

- 이미지는 외부 API로 업로드하지 않습니다.
- AI 배경 제거는 로컬 CPU에서 실행됩니다.
- 첫 AI 사용 시에는 모델 파일 다운로드를 위해 인터넷 연결이 필요합니다.
- 다운로드된 모델은 `%LOCALAPPDATA%\BoundaryCleaner\models`에 저장됩니다.
- 저장 시 원본 이미지는 덮어쓰지 않고 새 PNG 파일을 만듭니다.
- API 키, 토큰, 비밀번호, 계정 정보는 프로젝트에 포함하지 않습니다.
- `.venv`, `node_modules`, `dist`, `dist-v2`, `build`, `src-tauri/target`, 캐시 폴더, 로컬 모델 파일은 Git 커밋 대상에서 제외합니다.

## 프로젝트 구조

```text
src/boundary_cleaner/
  app.py          PySide6 GUI
  ai.py           ONNX Runtime 기반 AI 마스크 생성
  processing.py   단색 제거, 경계 보정, PNG 저장 로직
  qt_images.py    Pillow 이미지를 Qt 이미지로 변환
frontend/
  main.ts         Tauri v2 UI
  styles.css      Tauri v2 스타일
src-tauri/
  src/main.rs     Tauri 명령과 캐시 관리
  src/image_ops.rs Rust 단색 제거/경계 보정
  src/ai.rs       Rust ONNX Runtime AI 추론
  tauri.conf.json Tauri 앱 설정
tests/
  test_processing.py
scripts/
  build.ps1
  build-fast.ps1
  build-v2.ps1
  make_icon.py
assets/
  app_icon.ico
  app_icon.png
BoundaryCleaner.spec
pyproject.toml
package.json
```

## 문제 해결

### AI 모델 다운로드가 실패하는 경우

인터넷 연결을 확인한 뒤 다시 `배경 제거`를 누릅니다. AI 모델 다운로드가 실패해도 단색 배경 제거 모드는 계속 사용할 수 있습니다.

### EXE 빌드 중 파일 접근 거부가 나는 경우

기존 `BoundaryCleaner.exe`가 실행 중이면 PyInstaller가 덮어쓸 수 없습니다. 실행 중인 앱을 닫고 다시 빌드합니다.

### 큰 이미지가 느린 경우

AI 추론은 CPU로 실행됩니다. 큰 이미지는 처리 시간이 걸릴 수 있습니다. 단색 배경이면 단색 배경 제거 모드가 더 빠릅니다.
