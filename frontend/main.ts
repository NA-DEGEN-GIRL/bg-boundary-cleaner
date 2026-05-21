import { invoke } from "@tauri-apps/api/core";
import { getCurrentWebview } from "@tauri-apps/api/webview";
import { open, save } from "@tauri-apps/plugin-dialog";
import "./styles.css";

type Mode = "ai" | "color";

type LoadedImage = {
  path: string;
  fileName: string;
  width: number;
  height: number;
  previewWidth: number;
  previewHeight: number;
  previewPngBase64: string;
  suggestedOutput: string;
  suggestedColor: [number, number, number];
};

type ColorSettings = {
  tolerance: number;
  softness: number;
};

type EdgeSettings = {
  threshold: number;
  feather: number;
  expandContract: number;
  cleanup: number;
  spillReduction: number;
};

type ProcessResult = {
  width: number;
  height: number;
  pngBase64: string;
};

type CanvasState = {
  image: HTMLImageElement | null;
  zoom: number;
  panX: number;
  panY: number;
  dragging: boolean;
  lastX: number;
  lastY: number;
};

const app = document.querySelector<HTMLDivElement>("#app")!;

app.innerHTML = `
  <main class="app">
    <section class="workspace">
      <div class="panel">
        <h2 class="panel-title">원본</h2>
        <div class="canvas-shell">
          <canvas id="sourceCanvas"></canvas>
          <div id="sourcePlaceholder" class="placeholder">이미지를 열거나 드래그하세요</div>
        </div>
      </div>
      <div class="panel">
        <h2 class="panel-title">결과</h2>
        <div class="canvas-shell">
          <canvas id="resultCanvas"></canvas>
          <div id="resultPlaceholder" class="placeholder">처리 결과가 표시됩니다</div>
        </div>
      </div>
    </section>
    <aside class="controls">
      <div class="button-row">
        <button id="openButton">열기</button>
        <button id="processButton">배경 제거</button>
        <button id="saveButton" disabled>PNG 저장</button>
      </div>

      <fieldset>
        <legend>처리</legend>
        <label class="field">모드
          <select id="modeSelect">
            <option value="ai">AI 배경 제거</option>
            <option value="color">단색 배경 제거</option>
          </select>
        </label>
        <label class="field">AI 모델
          <select id="modelSelect">
            <option>silueta</option>
            <option>u2net</option>
            <option>isnet-general-use</option>
            <option>isnet-anime</option>
          </select>
        </label>
      </fieldset>

      <fieldset>
        <legend>단색 배경</legend>
        <button id="colorButton" class="color-button">RGB 255, 255, 255</button>
        ${slider("tolerance", "Tolerance", 0, 140, 18, "선택한 색과 얼마나 비슷한 색까지 투명하게 만들지 정합니다.")}
        ${slider("softness", "Softness", 0, 140, 25, "색 경계를 얼마나 부드럽게 처리할지 정합니다.")}
      </fieldset>

      <fieldset>
        <legend>경계 보정</legend>
        ${slider("threshold", "Threshold", 0, 254, 8, "약하게 남은 반투명 배경을 잘라냅니다.")}
        ${slider("feather", "Feather", 0, 30, 2, "경계를 부드럽게 흐립니다.")}
        ${slider("expand", "Expand", -20, 20, 0, "양수는 피사체 영역을 넓히고, 음수는 안쪽으로 깎습니다.")}
        ${slider("cleanup", "Cleanup", 0, 8, 1, "작은 구멍, 점 노이즈, 울퉁불퉁한 마스크를 정리합니다.")}
        ${slider("spill", "Spill", 0, 100, 25, "피사체 가장자리에 묻은 배경색 번짐을 줄입니다.")}
      </fieldset>

      <fieldset>
        <legend>보기</legend>
        <label class="field">배경
          <select id="backgroundSelect">
            <option value="checker">체커보드</option>
            <option value="white">흰색</option>
            <option value="black">검정</option>
            <option value="green">초록</option>
          </select>
        </label>
        ${slider("zoom", "Zoom", 25, 400, 100, "Ctrl + 마우스 휠로도 확대/축소할 수 있습니다.")}
      </fieldset>

      <div id="status" class="status">준비됨</div>
    </aside>
  </main>
`;

function slider(id: string, label: string, min: number, max: number, value: number, title: string): string {
  return `
    <label title="${title}">
      <span>${label}</span>
      <span class="slider">
        <input id="${id}Slider" type="range" min="${min}" max="${max}" value="${value}" />
        <output id="${id}Value">${value}</output>
      </span>
    </label>
  `;
}

const sourceCanvas = document.querySelector<HTMLCanvasElement>("#sourceCanvas")!;
const resultCanvas = document.querySelector<HTMLCanvasElement>("#resultCanvas")!;
const sourcePlaceholder = document.querySelector<HTMLDivElement>("#sourcePlaceholder")!;
const resultPlaceholder = document.querySelector<HTMLDivElement>("#resultPlaceholder")!;
const statusEl = document.querySelector<HTMLDivElement>("#status")!;
const openButton = document.querySelector<HTMLButtonElement>("#openButton")!;
const processButton = document.querySelector<HTMLButtonElement>("#processButton")!;
const saveButton = document.querySelector<HTMLButtonElement>("#saveButton")!;
const modeSelect = document.querySelector<HTMLSelectElement>("#modeSelect")!;
const modelSelect = document.querySelector<HTMLSelectElement>("#modelSelect")!;
const backgroundSelect = document.querySelector<HTMLSelectElement>("#backgroundSelect")!;
const colorButton = document.querySelector<HTMLButtonElement>("#colorButton")!;

const sourceState: CanvasState = { image: null, zoom: 1, panX: 0, panY: 0, dragging: false, lastX: 0, lastY: 0 };
const resultState: CanvasState = { image: null, zoom: 1, panX: 0, panY: 0, dragging: false, lastX: 0, lastY: 0 };

let loaded: LoadedImage | null = null;
let result: ProcessResult | null = null;
let selectedColor: [number, number, number] = [255, 255, 255];
let processTimer = 0;
let pickingColor = false;

bindCanvas(sourceCanvas, sourceState);
bindCanvas(resultCanvas, resultState);
resizeCanvases();
window.addEventListener("resize", resizeCanvases);

openButton.addEventListener("click", openImage);
processButton.addEventListener("click", processCurrent);
saveButton.addEventListener("click", saveResult);
backgroundSelect.addEventListener("change", drawAll);
modeSelect.addEventListener("change", () => {
  modelSelect.disabled = mode() === "color";
  scheduleProcess();
});
colorButton.addEventListener("click", pickColorFromCorner);
modelSelect.addEventListener("change", scheduleProcess);

void getCurrentWebview().onDragDropEvent((event) => {
  if (event.payload.type === "drop" && event.payload.paths.length > 0) {
    void loadImage(event.payload.paths[0]);
  }
});

for (const id of ["tolerance", "softness", "threshold", "feather", "expand", "cleanup", "spill", "zoom"]) {
  const input = document.querySelector<HTMLInputElement>(`#${id}Slider`)!;
  const output = document.querySelector<HTMLOutputElement>(`#${id}Value`)!;
  input.addEventListener("input", () => {
    output.value = input.value;
    if (id === "zoom") {
      setZoom(Number(input.value));
    } else {
      scheduleProcess();
    }
  });
}

async function openImage(): Promise<void> {
  const path = await open({
    multiple: false,
    filters: [{ name: "Images", extensions: ["png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff"] }]
  });
  if (typeof path === "string") {
    await loadImage(path);
  }
}

async function loadImage(path: string): Promise<void> {
  setStatus("이미지 여는 중...");
  loaded = await invoke<LoadedImage>("load_image", { path });
  selectedColor = loaded.suggestedColor;
  updateColorButton();
  result = null;
  saveButton.disabled = true;
  sourceState.image = await loadDataUrl(loaded.previewPngBase64);
  resultState.image = null;
  sourcePlaceholder.hidden = true;
  resultPlaceholder.hidden = false;
  resetView();
  setStatus(`열림: ${loaded.fileName}`);
  if (mode() === "color") {
    scheduleProcess();
  }
}

async function processCurrent(): Promise<void> {
  if (!loaded) {
    setStatus("먼저 이미지를 열어주세요");
    return;
  }
  setBusy(true);
  try {
    const currentMode = mode();
    setStatus(currentMode === "color" ? "단색 배경 처리 중..." : "AI 모델 준비 및 추론 중...");
    const command = currentMode === "color" ? "process_color_preview" : "process_ai_preview";
    result = await invoke<ProcessResult>(command, {
      path: loaded.path,
      selectedColor,
      colorSettings: colorSettings(),
      edgeSettings: edgeSettings(),
      modelName: modelSelect.value
    });
    resultState.image = await loadDataUrl(result.pngBase64);
    resultPlaceholder.hidden = true;
    saveButton.disabled = false;
    drawAll();
    setStatus("미리보기 완료");
  } catch (error) {
    setStatus(String(error));
  } finally {
    setBusy(false);
  }
}

async function saveResult(): Promise<void> {
  if (!loaded || !result) {
    return;
  }
  const output = await save({
    defaultPath: loaded.suggestedOutput,
    filters: [{ name: "PNG Image", extensions: ["png"] }]
  });
  if (!output) {
    return;
  }
  setBusy(true);
  try {
    await invoke("save_result", {
      path: loaded.path,
      outputPath: output,
      mode: mode(),
      selectedColor,
      colorSettings: colorSettings(),
      edgeSettings: edgeSettings(),
      modelName: modelSelect.value
    });
    setStatus(`저장 완료: ${output}`);
  } catch (error) {
    setStatus(String(error));
  } finally {
    setBusy(false);
  }
}

function scheduleProcess(): void {
  if (!loaded) {
    return;
  }
  window.clearTimeout(processTimer);
  processTimer = window.setTimeout(processCurrent, 140);
}

function mode(): Mode {
  return modeSelect.value as Mode;
}

function colorSettings(): ColorSettings {
  return {
    tolerance: sliderValue("tolerance"),
    softness: sliderValue("softness")
  };
}

function edgeSettings(): EdgeSettings {
  return {
    threshold: sliderValue("threshold"),
    feather: sliderValue("feather"),
    expandContract: sliderValue("expand"),
    cleanup: sliderValue("cleanup"),
    spillReduction: sliderValue("spill")
  };
}

function sliderValue(id: string): number {
  return Number(document.querySelector<HTMLInputElement>(`#${id}Slider`)!.value);
}

function setZoom(percent: number): void {
  sourceState.zoom = percent / 100;
  resultState.zoom = percent / 100;
  drawAll();
}

function bindCanvas(canvas: HTMLCanvasElement, state: CanvasState): void {
  canvas.addEventListener("mousedown", (event) => {
    if (!state.image) return;
    if (canvas === sourceCanvas && pickingColor) {
      pickColorAt(event);
      return;
    }
    state.dragging = true;
    state.lastX = event.clientX;
    state.lastY = event.clientY;
    canvas.classList.add("dragging");
  });
  window.addEventListener("mouseup", () => {
    state.dragging = false;
    canvas.classList.remove("dragging");
  });
  canvas.addEventListener("mousemove", (event) => {
    if (!state.dragging) return;
    state.panX += event.clientX - state.lastX;
    state.panY += event.clientY - state.lastY;
    state.lastX = event.clientX;
    state.lastY = event.clientY;
    drawAll();
  });
  canvas.addEventListener("wheel", (event) => {
    if (!event.ctrlKey) return;
    event.preventDefault();
    const zoomInput = document.querySelector<HTMLInputElement>("#zoomSlider")!;
    const next = Math.max(25, Math.min(400, Number(zoomInput.value) + (event.deltaY < 0 ? 10 : -10)));
    zoomInput.value = String(next);
    document.querySelector<HTMLOutputElement>("#zoomValue")!.value = String(next);
    setZoom(next);
  }, { passive: false });
}

function drawAll(): void {
  drawCanvas(sourceCanvas, sourceState);
  drawCanvas(resultCanvas, resultState);
}

function drawCanvas(canvas: HTMLCanvasElement, state: CanvasState): void {
  const context = canvas.getContext("2d")!;
  context.clearRect(0, 0, canvas.width, canvas.height);
  paintBackground(context, canvas.width, canvas.height);
  if (!state.image) return;
  const width = state.image.width * state.zoom;
  const height = state.image.height * state.zoom;
  const x = canvas.width / 2 - width / 2 + state.panX;
  const y = canvas.height / 2 - height / 2 + state.panY;
  context.imageSmoothingEnabled = true;
  context.drawImage(state.image, x, y, width, height);
}

function paintBackground(context: CanvasRenderingContext2D, width: number, height: number): void {
  const bg = backgroundSelect.value;
  if (bg !== "checker") {
    context.fillStyle = bg === "white" ? "#ffffff" : bg === "black" ? "#111111" : "#18a058";
    context.fillRect(0, 0, width, height);
    return;
  }
  const cell = 14;
  for (let y = 0; y < height; y += cell) {
    for (let x = 0; x < width; x += cell) {
      context.fillStyle = ((x / cell + y / cell) % 2 === 0) ? "#ffffff" : "#d9dee7";
      context.fillRect(x, y, cell, cell);
    }
  }
}

function resizeCanvases(): void {
  for (const canvas of [sourceCanvas, resultCanvas]) {
    const rect = canvas.parentElement!.getBoundingClientRect();
    canvas.width = Math.max(1, Math.round(rect.width));
    canvas.height = Math.max(1, Math.round(rect.height));
    canvas.style.width = `${rect.width}px`;
    canvas.style.height = `${rect.height}px`;
  }
  drawAll();
}

function resetView(): void {
  const zoom = sliderValue("zoom") / 100;
  for (const state of [sourceState, resultState]) {
    state.zoom = zoom;
    state.panX = 0;
    state.panY = 0;
  }
  drawAll();
}

function pickColorFromCorner(): void {
  if (!loaded) return;
  pickingColor = !pickingColor;
  colorButton.classList.toggle("active", pickingColor);
  setStatus(pickingColor ? "원본 이미지에서 지울 배경색을 클릭하세요" : "스포이드 해제");
}

function pickColorAt(event: MouseEvent): void {
  const image = sourceState.image;
  if (!image) return;

  const rect = sourceCanvas.getBoundingClientRect();
  const canvasX = event.clientX - rect.left;
  const canvasY = event.clientY - rect.top;
  const width = image.width * sourceState.zoom;
  const height = image.height * sourceState.zoom;
  const imageX = sourceCanvas.width / 2 - width / 2 + sourceState.panX;
  const imageY = sourceCanvas.height / 2 - height / 2 + sourceState.panY;
  const pixelX = Math.floor((canvasX - imageX) / sourceState.zoom);
  const pixelY = Math.floor((canvasY - imageY) / sourceState.zoom);
  if (pixelX < 0 || pixelY < 0 || pixelX >= image.width || pixelY >= image.height) {
    return;
  }

  const sample = document.createElement("canvas");
  sample.width = image.width;
  sample.height = image.height;
  const context = sample.getContext("2d", { willReadFrequently: true })!;
  context.drawImage(image, 0, 0);
  const pixel = context.getImageData(pixelX, pixelY, 1, 1).data;
  selectedColor = [pixel[0], pixel[1], pixel[2]];
  pickingColor = false;
  colorButton.classList.remove("active");
  updateColorButton();
  modeSelect.value = "color";
  modelSelect.disabled = true;
  scheduleProcess();
}

function updateColorButton(): void {
  colorButton.textContent = `RGB ${selectedColor[0]}, ${selectedColor[1]}, ${selectedColor[2]}`;
  colorButton.style.backgroundColor = `rgb(${selectedColor[0]}, ${selectedColor[1]}, ${selectedColor[2]})`;
}

function loadDataUrl(base64: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = reject;
    image.src = `data:image/png;base64,${base64}`;
  });
}

function setBusy(busy: boolean): void {
  openButton.disabled = busy;
  processButton.disabled = busy;
  saveButton.disabled = busy || !result;
}

function setStatus(message: string): void {
  statusEl.textContent = message;
}
