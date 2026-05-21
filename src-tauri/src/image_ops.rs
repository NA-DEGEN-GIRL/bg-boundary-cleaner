use std::fs;
use std::path::{Path, PathBuf};

use anyhow::{anyhow, Context, Result};
use image::imageops::FilterType;
use image::{ImageReader, RgbaImage};
use rayon::prelude::*;

const SUPPORTED_EXTENSIONS: &[&str] = &["png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff"];

#[derive(Clone, Copy)]
pub struct ColorRemovalSettings {
    pub tolerance: i32,
    pub softness: i32,
}

#[derive(Clone, Copy)]
pub struct EdgeSettings {
    pub threshold: i32,
    pub feather: i32,
    pub expand_contract: i32,
    pub cleanup: i32,
    pub spill_reduction: i32,
}

pub fn ensure_supported(path: &Path) -> Result<()> {
    let extension = path
        .extension()
        .and_then(|value| value.to_str())
        .map(str::to_ascii_lowercase)
        .unwrap_or_default();
    if SUPPORTED_EXTENSIONS.iter().any(|item| *item == extension) {
        return Ok(());
    }
    Err(anyhow!("지원하지 않는 이미지 형식입니다: {}", extension))
}

pub fn load_rgba(path: &Path) -> Result<RgbaImage> {
    ensure_supported(path)?;
    let image = ImageReader::open(path)
        .with_context(|| format!("이미지를 열 수 없습니다: {}", path.display()))?
        .with_guessed_format()
        .context("이미지 형식을 판별할 수 없습니다.")?
        .decode()
        .context("이미지 디코딩에 실패했습니다.")?;
    Ok(image.to_rgba8())
}

pub fn resized_for_preview(image: &RgbaImage, max_dimension: u32) -> RgbaImage {
    let (width, height) = image.dimensions();
    let largest = width.max(height);
    if largest <= max_dimension {
        return image.clone();
    }
    let scale = max_dimension as f32 / largest as f32;
    let target_width = ((width as f32 * scale).round() as u32).max(1);
    let target_height = ((height as f32 * scale).round() as u32).max(1);
    image::imageops::resize(image, target_width, target_height, FilterType::Lanczos3)
}

pub fn process_color_removal(
    image: &RgbaImage,
    selected_rgb: [u8; 3],
    color_settings: ColorRemovalSettings,
    edge_settings: EdgeSettings,
) -> RgbaImage {
    let mask = compute_color_mask(image, selected_rgb, color_settings);
    apply_mask_to_image(image, &mask, edge_settings, Some(selected_rgb))
}

pub fn compute_color_mask(
    image: &RgbaImage,
    selected_rgb: [u8; 3],
    settings: ColorRemovalSettings,
) -> Vec<u8> {
    let selected_lab = rgb_to_lab(selected_rgb[0], selected_rgb[1], selected_rgb[2]);
    let tolerance = settings.tolerance.clamp(0, 255) as f32;
    let softness = settings.softness.clamp(0, 255) as f32;

    image
        .as_raw()
        .par_chunks_exact(4)
        .map(|pixel| {
            let lab = rgb_to_lab(pixel[0], pixel[1], pixel[2]);
            let distance = ((lab[0] - selected_lab[0]).powi(2)
                + (lab[1] - selected_lab[1]).powi(2)
                + (lab[2] - selected_lab[2]).powi(2))
            .sqrt();

            if softness <= f32::EPSILON {
                if distance <= tolerance {
                    0
                } else {
                    255
                }
            } else {
                (((distance - tolerance) / softness).clamp(0.0, 1.0) * 255.0).round() as u8
            }
        })
        .collect()
}

pub fn apply_mask_to_image(
    image: &RgbaImage,
    base_mask: &[u8],
    settings: EdgeSettings,
    spill_background: Option<[u8; 3]>,
) -> RgbaImage {
    let (width, height) = image.dimensions();
    let adjusted = apply_edge_settings(base_mask, width as usize, height as usize, settings);
    let mut output = image.clone();

    output
        .as_mut()
        .par_chunks_exact_mut(4)
        .zip(adjusted.par_iter())
        .for_each(|(pixel, mask_alpha)| {
            let original_alpha = pixel[3] as u16;
            pixel[3] = ((*mask_alpha as u16 * original_alpha) / 255) as u8;
        });

    let spill = settings.spill_reduction.clamp(0, 100);
    if spill > 0 {
        let background = spill_background.unwrap_or_else(|| estimate_border_background(image));
        reduce_edge_spill(&mut output, background, spill);
    }

    output
}

pub fn apply_edge_settings(
    mask: &[u8],
    width: usize,
    height: usize,
    settings: EdgeSettings,
) -> Vec<u8> {
    let mut alpha = mask.to_vec();

    let threshold = settings.threshold.clamp(0, 254) as u8;
    if threshold > 0 {
        let threshold_f = threshold as f32;
        alpha.par_iter_mut().for_each(|value| {
            if *value <= threshold {
                *value = 0;
            } else {
                *value = (((*value as f32 - threshold_f) * (255.0 / (255.0 - threshold_f)))
                    .clamp(0.0, 255.0))
                .round() as u8;
            }
        });
    }

    let cleanup = settings.cleanup.clamp(0, 12) as usize;
    if cleanup > 0 {
        alpha = min_filter(
            &max_filter(&alpha, width, height, cleanup),
            width,
            height,
            cleanup,
        );
        alpha = max_filter(
            &min_filter(&alpha, width, height, cleanup / 2),
            width,
            height,
            cleanup / 2,
        );
    }

    let amount = settings.expand_contract.clamp(-40, 40);
    if amount > 0 {
        alpha = max_filter(&alpha, width, height, amount as usize);
    } else if amount < 0 {
        alpha = min_filter(&alpha, width, height, (-amount) as usize);
    }

    let feather = settings.feather.clamp(0, 50) as usize;
    if feather > 0 {
        alpha = box_blur(&alpha, width, height, feather);
        alpha = box_blur(&alpha, width, height, feather);
    }

    alpha
}

pub fn estimate_border_background(image: &RgbaImage) -> [u8; 3] {
    let (width, height) = image.dimensions();
    let band_x = (width / 30).max(1);
    let band_y = (height / 30).max(1);
    let mut sum = [0u64; 3];
    let mut count = 0u64;

    for (x, y, pixel) in image.enumerate_pixels() {
        if x < band_x || y < band_y || x >= width - band_x || y >= height - band_y {
            sum[0] += pixel[0] as u64;
            sum[1] += pixel[1] as u64;
            sum[2] += pixel[2] as u64;
            count += 1;
        }
    }

    if count == 0 {
        return [255, 255, 255];
    }

    [
        (sum[0] / count) as u8,
        (sum[1] / count) as u8,
        (sum[2] / count) as u8,
    ]
}

pub fn sample_corner_color(image: &RgbaImage) -> [u8; 3] {
    let (width, height) = image.dimensions();
    let corners = [
        image.get_pixel(0, 0),
        image.get_pixel(width - 1, 0),
        image.get_pixel(0, height - 1),
        image.get_pixel(width - 1, height - 1),
    ];
    let mut channels = [[0u8; 4]; 3];
    for (index, pixel) in corners.iter().enumerate() {
        channels[0][index] = pixel[0];
        channels[1][index] = pixel[1];
        channels[2][index] = pixel[2];
    }
    for channel in &mut channels {
        channel.sort_unstable();
    }
    [
        ((channels[0][1] as u16 + channels[0][2] as u16) / 2) as u8,
        ((channels[1][1] as u16 + channels[1][2] as u16) / 2) as u8,
        ((channels[2][1] as u16 + channels[2][2] as u16) / 2) as u8,
    ]
}

pub fn suggest_output_path(input_path: &Path) -> PathBuf {
    let stem = input_path
        .file_stem()
        .and_then(|value| value.to_str())
        .unwrap_or("image");
    let parent = input_path.parent().unwrap_or_else(|| Path::new("."));
    let first = parent.join(format!("{stem}_transparent.png"));
    if !first.exists() {
        return first;
    }
    for index in 2..10_000 {
        let candidate = parent.join(format!("{stem}_transparent_{index}.png"));
        if !candidate.exists() {
            return candidate;
        }
    }
    first
}

pub fn save_rgba_png(image: &RgbaImage, output_path: &Path) -> Result<()> {
    if let Some(parent) = output_path.parent() {
        fs::create_dir_all(parent)?;
    }
    image
        .save_with_format(output_path, image::ImageFormat::Png)
        .with_context(|| format!("PNG 저장에 실패했습니다: {}", output_path.display()))
}

fn reduce_edge_spill(image: &mut RgbaImage, background: [u8; 3], strength: i32) {
    let strength = (strength as f32 / 100.0) * 0.85;
    image.as_mut().par_chunks_exact_mut(4).for_each(|pixel| {
        let alpha = pixel[3] as f32 / 255.0;
        if !(0.02..0.98).contains(&alpha) {
            return;
        }
        let factor = (1.0 - alpha) * strength;
        for channel in 0..3 {
            let current = pixel[channel] as f32;
            let corrected = current + (current - background[channel] as f32) * factor;
            pixel[channel] = corrected.clamp(0.0, 255.0).round() as u8;
        }
    });
}

fn max_filter(src: &[u8], width: usize, height: usize, radius: usize) -> Vec<u8> {
    if radius == 0 {
        return src.to_vec();
    }
    let mut temp = vec![0u8; src.len()];
    temp.par_chunks_mut(width).enumerate().for_each(|(y, row)| {
        let offset = y * width;
        for (x, value) in row.iter_mut().enumerate() {
            let start = x.saturating_sub(radius);
            let end = (x + radius + 1).min(width);
            *value = src[offset + start..offset + end]
                .iter()
                .copied()
                .max()
                .unwrap_or(0);
        }
    });

    let mut output = vec![0u8; src.len()];
    output
        .par_chunks_mut(width)
        .enumerate()
        .for_each(|(y, row)| {
            let start_y = y.saturating_sub(radius);
            let end_y = (y + radius + 1).min(height);
            for (x, value) in row.iter_mut().enumerate() {
                let mut max_value = 0u8;
                for yy in start_y..end_y {
                    max_value = max_value.max(temp[yy * width + x]);
                }
                *value = max_value;
            }
        });
    output
}

fn min_filter(src: &[u8], width: usize, height: usize, radius: usize) -> Vec<u8> {
    if radius == 0 {
        return src.to_vec();
    }
    let mut temp = vec![0u8; src.len()];
    temp.par_chunks_mut(width).enumerate().for_each(|(y, row)| {
        let offset = y * width;
        for (x, value) in row.iter_mut().enumerate() {
            let start = x.saturating_sub(radius);
            let end = (x + radius + 1).min(width);
            *value = src[offset + start..offset + end]
                .iter()
                .copied()
                .min()
                .unwrap_or(255);
        }
    });

    let mut output = vec![0u8; src.len()];
    output
        .par_chunks_mut(width)
        .enumerate()
        .for_each(|(y, row)| {
            let start_y = y.saturating_sub(radius);
            let end_y = (y + radius + 1).min(height);
            for (x, value) in row.iter_mut().enumerate() {
                let mut min_value = 255u8;
                for yy in start_y..end_y {
                    min_value = min_value.min(temp[yy * width + x]);
                }
                *value = min_value;
            }
        });
    output
}

fn box_blur(src: &[u8], width: usize, height: usize, radius: usize) -> Vec<u8> {
    if radius == 0 {
        return src.to_vec();
    }
    let stride = width + 1;
    let mut integral = vec![0u32; (width + 1) * (height + 1)];
    for y in 0..height {
        let mut row_sum = 0u32;
        for x in 0..width {
            row_sum += src[y * width + x] as u32;
            integral[(y + 1) * stride + x + 1] = integral[y * stride + x + 1] + row_sum;
        }
    }

    let mut output = vec![0u8; src.len()];
    output
        .par_chunks_mut(width)
        .enumerate()
        .for_each(|(y, row)| {
            let y0 = y.saturating_sub(radius);
            let y1 = (y + radius + 1).min(height);
            for (x, value) in row.iter_mut().enumerate() {
                let x0 = x.saturating_sub(radius);
                let x1 = (x + radius + 1).min(width);
                let area = ((x1 - x0) * (y1 - y0)) as u32;
                let sum = integral[y1 * stride + x1] + integral[y0 * stride + x0]
                    - integral[y0 * stride + x1]
                    - integral[y1 * stride + x0];
                *value = (sum / area) as u8;
            }
        });
    output
}

fn rgb_to_lab(red: u8, green: u8, blue: u8) -> [f32; 3] {
    let r = srgb_to_linear(red as f32 / 255.0);
    let g = srgb_to_linear(green as f32 / 255.0);
    let b = srgb_to_linear(blue as f32 / 255.0);

    let x = (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047;
    let y = 0.2126729 * r + 0.7151522 * g + 0.0721750 * b;
    let z = (0.0193339 * r + 0.1191920 * g + 0.9503041 * b) / 1.08883;

    let fx = lab_f(x);
    let fy = lab_f(y);
    let fz = lab_f(z);

    [
        (116.0 * fy - 16.0) * 255.0 / 100.0,
        500.0 * (fx - fy) + 128.0,
        200.0 * (fy - fz) + 128.0,
    ]
}

fn srgb_to_linear(value: f32) -> f32 {
    if value > 0.04045 {
        ((value + 0.055) / 1.055).powf(2.4)
    } else {
        value / 12.92
    }
}

fn lab_f(value: f32) -> f32 {
    let epsilon = 216.0 / 24389.0;
    let kappa = 24389.0 / 27.0;
    if value > epsilon {
        value.cbrt()
    } else {
        (kappa * value + 16.0) / 116.0
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use image::{Rgba, RgbaImage};

    #[test]
    fn selected_color_becomes_transparent() {
        let mut image = RgbaImage::new(2, 1);
        image.put_pixel(0, 0, Rgba([255, 255, 255, 255]));
        image.put_pixel(1, 0, Rgba([0, 0, 0, 255]));

        let mask = compute_color_mask(
            &image,
            [255, 255, 255],
            ColorRemovalSettings {
                tolerance: 2,
                softness: 0,
            },
        );

        assert_eq!(mask, vec![0, 255]);
    }

    #[test]
    fn expand_grows_foreground_mask() {
        let mask = vec![0, 255, 0];
        let adjusted = apply_edge_settings(
            &mask,
            3,
            1,
            EdgeSettings {
                threshold: 0,
                feather: 0,
                expand_contract: 1,
                cleanup: 0,
                spill_reduction: 0,
            },
        );

        assert_eq!(adjusted, vec![255, 255, 255]);
    }
}
