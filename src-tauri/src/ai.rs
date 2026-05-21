use std::collections::HashMap;
use std::fs;
use std::io::Read;
use std::path::PathBuf;
use std::sync::{Arc, Mutex};

use anyhow::{anyhow, Context, Result};
use image::imageops::FilterType;
use image::{GrayImage, ImageBuffer, Luma, RgbaImage};
use md5::{Digest, Md5};
use ndarray::Array4;
use ort::session::Session;
use ort::value::TensorRef;

#[derive(Clone, Copy)]
struct ModelSpec {
    url: &'static str,
    md5: &'static str,
    size: u32,
    mean: [f32; 3],
    std: [f32; 3],
    clip: bool,
}

pub fn infer_mask(
    image: &RgbaImage,
    model_name: &str,
    sessions: Arc<Mutex<HashMap<String, Session>>>,
) -> Result<Vec<u8>> {
    let spec = model_spec(model_name)?;
    let model_path = ensure_model_file(model_name, spec)?;
    let input = normalize_image(image, spec);

    let mut values = {
        let mut guard = sessions
            .lock()
            .map_err(|_| anyhow!("AI 세션 잠금에 실패했습니다."))?;
        if !guard.contains_key(model_name) {
            let session = Session::builder()
                .map_err(|error| anyhow!("{error}"))?
                .with_intra_threads(thread_count())
                .map_err(|error| anyhow!("{error}"))?
                .commit_from_file(model_path)
                .map_err(|error| anyhow!("{error}"))?;
            guard.insert(model_name.to_string(), session);
        }

        let session = guard
            .get_mut(model_name)
            .ok_or_else(|| anyhow!("AI 세션을 만들 수 없습니다."))?;
        let input_tensor =
            TensorRef::from_array_view(&input).map_err(|error| anyhow!("{error}"))?;
        let outputs = session
            .run(ort::inputs![input_tensor])
            .map_err(|error| anyhow!("{error}"))?;
        let (_shape, data) = outputs[0]
            .try_extract_tensor::<f32>()
            .map_err(|error| anyhow!("{error}"))?;
        data.to_vec()
    };

    normalize_prediction(&mut values, spec.clip);
    resize_mask_to_image(values, spec.size, image.width(), image.height())
}

fn model_spec(model_name: &str) -> Result<ModelSpec> {
    match model_name {
        "silueta" => Ok(ModelSpec {
            url: "https://github.com/danielgatis/rembg/releases/download/v0.0.0/silueta.onnx",
            md5: "55e59e0d8062d2f5d013f4725ee84782",
            size: 320,
            mean: [0.485, 0.456, 0.406],
            std: [0.229, 0.224, 0.225],
            clip: false,
        }),
        "u2net" => Ok(ModelSpec {
            url: "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net.onnx",
            md5: "60024c5c889badc19c04ad937298a77b",
            size: 320,
            mean: [0.485, 0.456, 0.406],
            std: [0.229, 0.224, 0.225],
            clip: true,
        }),
        "isnet-general-use" => Ok(ModelSpec {
            url: "https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-general-use.onnx",
            md5: "fc16ebd8b0c10d971d3513d564d01e29",
            size: 1024,
            mean: [0.5, 0.5, 0.5],
            std: [1.0, 1.0, 1.0],
            clip: false,
        }),
        "isnet-anime" => Ok(ModelSpec {
            url: "https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-anime.onnx",
            md5: "6f184e756bb3bd901c8849220a83e38e",
            size: 1024,
            mean: [0.485, 0.456, 0.406],
            std: [1.0, 1.0, 1.0],
            clip: false,
        }),
        _ => Err(anyhow!("지원하지 않는 AI 모델입니다: {model_name}")),
    }
}

fn ensure_model_file(model_name: &str, spec: ModelSpec) -> Result<PathBuf> {
    let model_path = model_home()?.join(format!("{model_name}.onnx"));
    if model_path.exists() && md5_file(&model_path)? == spec.md5 {
        return Ok(model_path);
    }

    fs::create_dir_all(
        model_path
            .parent()
            .context("모델 폴더를 찾을 수 없습니다.")?,
    )?;
    let temp_path = model_path.with_extension("onnx.download");
    let bytes = ureq::get(spec.url)
        .call()
        .with_context(|| format!("AI 모델 다운로드에 실패했습니다: {model_name}"))?
        .body_mut()
        .with_config()
        .limit(450 * 1024 * 1024)
        .read_to_vec()
        .context("AI 모델 데이터를 읽을 수 없습니다.")?;
    fs::write(&temp_path, bytes).context("AI 모델 임시 파일을 쓸 수 없습니다.")?;

    let digest = md5_file(&temp_path)?;
    if digest != spec.md5 {
        let _ = fs::remove_file(&temp_path);
        return Err(anyhow!("AI 모델 체크섬이 맞지 않습니다: {model_name}"));
    }

    fs::rename(&temp_path, &model_path).context("AI 모델 캐시 저장에 실패했습니다.")?;
    Ok(model_path)
}

fn model_home() -> Result<PathBuf> {
    if let Some(local_app_data) = std::env::var_os("LOCALAPPDATA") {
        return Ok(PathBuf::from(local_app_data)
            .join("BoundaryCleaner")
            .join("models"));
    }
    Ok(std::env::current_dir()?
        .join("BoundaryCleaner")
        .join("models"))
}

fn normalize_image(image: &RgbaImage, spec: ModelSpec) -> Array4<f32> {
    let resized = image::imageops::resize(image, spec.size, spec.size, FilterType::Lanczos3);
    let max_value = resized
        .as_raw()
        .chunks_exact(4)
        .flat_map(|pixel| [pixel[0], pixel[1], pixel[2]])
        .max()
        .unwrap_or(255)
        .max(1) as f32;

    let mut input = Array4::<f32>::zeros((1, 3, spec.size as usize, spec.size as usize));
    for y in 0..spec.size as usize {
        for x in 0..spec.size as usize {
            let pixel = resized.get_pixel(x as u32, y as u32);
            input[[0, 0, y, x]] = (pixel[0] as f32 / max_value - spec.mean[0]) / spec.std[0];
            input[[0, 1, y, x]] = (pixel[1] as f32 / max_value - spec.mean[1]) / spec.std[1];
            input[[0, 2, y, x]] = (pixel[2] as f32 / max_value - spec.mean[2]) / spec.std[2];
        }
    }
    input
}

fn normalize_prediction(values: &mut [f32], clip: bool) {
    let mut min_value = f32::INFINITY;
    let mut max_value = f32::NEG_INFINITY;
    for value in values.iter().copied() {
        min_value = min_value.min(value);
        max_value = max_value.max(value);
    }

    let denominator = max_value - min_value;
    if denominator <= 1e-8 {
        values.fill(0.0);
        return;
    }

    for value in values {
        *value = (*value - min_value) / denominator;
        if clip {
            *value = value.clamp(0.0, 1.0);
        }
    }
}

fn resize_mask_to_image(
    values: Vec<f32>,
    model_size: u32,
    width: u32,
    height: u32,
) -> Result<Vec<u8>> {
    let expected = (model_size * model_size) as usize;
    if values.len() < expected {
        return Err(anyhow!("AI 출력 크기가 예상보다 작습니다."));
    }

    let mask_bytes: Vec<u8> = values
        .into_iter()
        .take(expected)
        .map(|value| (value.clamp(0.0, 1.0) * 255.0).round() as u8)
        .collect();
    let mask: GrayImage =
        ImageBuffer::<Luma<u8>, Vec<u8>>::from_raw(model_size, model_size, mask_bytes)
            .context("AI 마스크 이미지를 만들 수 없습니다.")?;
    let resized = image::imageops::resize(&mask, width, height, FilterType::Lanczos3);
    Ok(resized.into_raw())
}

fn md5_file(path: &PathBuf) -> Result<String> {
    let mut file = fs::File::open(path)?;
    let mut hasher = Md5::new();
    let mut buffer = [0u8; 1024 * 1024];
    loop {
        let count = file.read(&mut buffer)?;
        if count == 0 {
            break;
        }
        hasher.update(&buffer[..count]);
    }
    Ok(format!("{:x}", hasher.finalize()))
}

fn thread_count() -> usize {
    std::thread::available_parallelism()
        .map(|count| count.get().clamp(1, 4))
        .unwrap_or(1)
}
