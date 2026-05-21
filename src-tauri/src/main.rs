mod ai;
mod image_ops;

use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
use std::time::UNIX_EPOCH;

use anyhow::{Context, Result};
use base64::engine::general_purpose::STANDARD as BASE64;
use base64::Engine;
use image::ImageFormat;
use ort::session::Session;
use serde::{Deserialize, Serialize};
use tauri::State;

const PREVIEW_MAX_DIMENSION: u32 = 1800;

#[derive(Clone)]
struct AppState {
    sessions: Arc<Mutex<HashMap<String, Session>>>,
    ai_masks: Arc<Mutex<HashMap<String, Vec<u8>>>>,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct LoadedImage {
    path: String,
    file_name: String,
    width: u32,
    height: u32,
    preview_width: u32,
    preview_height: u32,
    preview_png_base64: String,
    suggested_output: String,
    suggested_color: [u8; 3],
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct ProcessResult {
    width: u32,
    height: u32,
    png_base64: String,
}

#[derive(Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
struct ColorSettings {
    tolerance: i32,
    softness: i32,
}

#[derive(Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
struct EdgeSettings {
    threshold: i32,
    feather: i32,
    expand_contract: i32,
    cleanup: i32,
    spill_reduction: i32,
}

#[tauri::command]
async fn load_image(path: String) -> Result<LoadedImage, String> {
    run_blocking(move || {
        let input_path = PathBuf::from(&path);
        image_ops::ensure_supported(&input_path)?;
        let image = image_ops::load_rgba(&input_path)?;
        let (width, height) = image.dimensions();
        let preview = image_ops::resized_for_preview(&image, PREVIEW_MAX_DIMENSION);
        let (preview_width, preview_height) = preview.dimensions();
        let file_name = input_path
            .file_name()
            .and_then(|value| value.to_str())
            .unwrap_or("image")
            .to_string();

        Ok(LoadedImage {
            path,
            file_name,
            width,
            height,
            preview_width,
            preview_height,
            preview_png_base64: encode_png_base64(&preview)?,
            suggested_output: image_ops::suggest_output_path(&input_path)
                .display()
                .to_string(),
            suggested_color: image_ops::sample_corner_color(&image),
        })
    })
    .await
}

#[tauri::command]
async fn process_color_preview(
    path: String,
    selected_color: [u8; 3],
    color_settings: ColorSettings,
    edge_settings: EdgeSettings,
) -> Result<ProcessResult, String> {
    run_blocking(move || {
        let image = preview_image(Path::new(&path))?;
        let result = image_ops::process_color_removal(
            &image,
            selected_color,
            image_ops::ColorRemovalSettings {
                tolerance: color_settings.tolerance,
                softness: color_settings.softness,
            },
            edge_settings.into(),
        );
        process_result(result)
    })
    .await
}

#[tauri::command]
async fn process_ai_preview(
    state: State<'_, AppState>,
    path: String,
    edge_settings: EdgeSettings,
    model_name: String,
) -> Result<ProcessResult, String> {
    let sessions = state.sessions.clone();
    let ai_masks = state.ai_masks.clone();
    run_blocking(move || {
        let image = preview_image(Path::new(&path))?;
        let mask = infer_ai_mask_cached(&image, Path::new(&path), &model_name, sessions, ai_masks)?;
        let background = image_ops::estimate_border_background(&image);
        let result =
            image_ops::apply_mask_to_image(&image, &mask, edge_settings.into(), Some(background));
        process_result(result)
    })
    .await
}

#[tauri::command]
async fn save_result(
    state: State<'_, AppState>,
    path: String,
    output_path: String,
    mode: String,
    selected_color: [u8; 3],
    color_settings: ColorSettings,
    edge_settings: EdgeSettings,
    model_name: String,
) -> Result<(), String> {
    let sessions = state.sessions.clone();
    let ai_masks = state.ai_masks.clone();
    run_blocking(move || {
        let image = image_ops::load_rgba(Path::new(&path))?;
        let edge = edge_settings.into();
        let result = if mode == "color" {
            image_ops::process_color_removal(
                &image,
                selected_color,
                image_ops::ColorRemovalSettings {
                    tolerance: color_settings.tolerance,
                    softness: color_settings.softness,
                },
                edge,
            )
        } else {
            let mask =
                infer_ai_mask_cached(&image, Path::new(&path), &model_name, sessions, ai_masks)?;
            let background = image_ops::estimate_border_background(&image);
            image_ops::apply_mask_to_image(&image, &mask, edge, Some(background))
        };
        image_ops::save_rgba_png(&result, Path::new(&output_path))?;
        Ok(())
    })
    .await
}

async fn run_blocking<T, F>(operation: F) -> Result<T, String>
where
    T: Send + 'static,
    F: FnOnce() -> Result<T> + Send + 'static,
{
    tauri::async_runtime::spawn_blocking(operation)
        .await
        .map_err(|error| error.to_string())?
        .map_err(|error| error.to_string())
}

fn preview_image(path: &Path) -> Result<image::RgbaImage> {
    let image = image_ops::load_rgba(path)?;
    Ok(image_ops::resized_for_preview(
        &image,
        PREVIEW_MAX_DIMENSION,
    ))
}

fn process_result(image: image::RgbaImage) -> Result<ProcessResult> {
    let (width, height) = image.dimensions();
    Ok(ProcessResult {
        width,
        height,
        png_base64: encode_png_base64(&image)?,
    })
}

fn infer_ai_mask_cached(
    image: &image::RgbaImage,
    path: &Path,
    model_name: &str,
    sessions: Arc<Mutex<HashMap<String, Session>>>,
    ai_masks: Arc<Mutex<HashMap<String, Vec<u8>>>>,
) -> Result<Vec<u8>> {
    let key = ai_cache_key(path, image, model_name);
    if let Some(mask) = ai_masks
        .lock()
        .map_err(|_| anyhow::anyhow!("AI 마스크 캐시 잠금에 실패했습니다."))?
        .get(&key)
        .cloned()
    {
        return Ok(mask);
    }

    let mask = ai::infer_mask(image, model_name, sessions)?;
    ai_masks
        .lock()
        .map_err(|_| anyhow::anyhow!("AI 마스크 캐시 잠금에 실패했습니다."))?
        .insert(key, mask.clone());
    Ok(mask)
}

fn ai_cache_key(path: &Path, image: &image::RgbaImage, model_name: &str) -> String {
    let metadata = std::fs::metadata(path).ok();
    let len = metadata.as_ref().map(|value| value.len()).unwrap_or(0);
    let modified = metadata
        .and_then(|value| value.modified().ok())
        .and_then(|value| value.duration_since(UNIX_EPOCH).ok())
        .map(|value| value.as_secs())
        .unwrap_or(0);
    let canonical = path
        .canonicalize()
        .unwrap_or_else(|_| path.to_path_buf())
        .display()
        .to_string();
    format!(
        "{}|{}|{}x{}|{}|{}",
        model_name,
        canonical,
        image.width(),
        image.height(),
        len,
        modified
    )
}

fn encode_png_base64(image: &image::RgbaImage) -> Result<String> {
    let mut output = std::io::Cursor::new(Vec::new());
    image::DynamicImage::ImageRgba8(image.clone())
        .write_to(&mut output, ImageFormat::Png)
        .context("PNG 인코딩에 실패했습니다.")?;
    Ok(BASE64.encode(output.into_inner()))
}

impl From<EdgeSettings> for image_ops::EdgeSettings {
    fn from(value: EdgeSettings) -> Self {
        Self {
            threshold: value.threshold,
            feather: value.feather,
            expand_contract: value.expand_contract,
            cleanup: value.cleanup,
            spill_reduction: value.spill_reduction,
        }
    }
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .manage(AppState {
            sessions: Arc::new(Mutex::new(HashMap::new())),
            ai_masks: Arc::new(Mutex::new(HashMap::new())),
        })
        .invoke_handler(tauri::generate_handler![
            load_image,
            process_color_preview,
            process_ai_preview,
            save_result
        ])
        .run(tauri::generate_context!())
        .expect("failed to run app");
}
