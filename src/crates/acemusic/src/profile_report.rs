//! The CLI, workbench and saved Markdown use identical per-song statistics, including old reports.
use serde_json::{Value, json};
use std::fmt::Write;

const STAGES: [&str; 3] = ["plan", "abc", "music"];
const REFERENCE: &str = include_str!("../../../../acemusic/profile/reference-20261129.json");

pub fn reference() -> Value {
    let mut report: Value = serde_json::from_str(REFERENCE).expect("bundled benchmark reference");
    enrich(&mut report);
    report
}

fn distribution(values: Vec<f64>) -> Value {
    let n = values.len();
    if n == 0 {
        return Value::Null;
    }
    let mean = values.iter().sum::<f64>() / n as f64;
    let sd = (n > 1)
        .then(|| (values.iter().map(|x| (x - mean).powi(2)).sum::<f64>() / (n - 1) as f64).sqrt());
    json!({"n":n,"mean":mean,"sd":sd})
}

fn window_seconds(sample: &Value, stage: &str) -> Option<f64> {
    let windows = sample["windows"].as_array()?;
    let active: Vec<_> = windows.iter().filter(|w| w["event"] == stage).collect();
    if active.is_empty() {
        return None;
    }
    active.iter().map(|w| w["seconds"].as_f64()).sum()
}

pub fn measure_row(row: &mut Value) {
    let serial_whole = row["mode"] == "whole" && row["concurrency"] == 1;
    let Some(samples) = row["samples"].as_array_mut() else {
        return;
    };
    if samples.is_empty() {
        return;
    }
    for sample in samples.iter_mut().filter(|s| s["status"] == "ok") {
        for name in STAGES {
            let stage = &sample["stages"][name];
            let Some(spans) = stage["spans"].as_array() else {
                continue;
            };
            let first_start = spans.first().and_then(|p| p["start"].as_f64());
            let first_output = spans
                .iter()
                .find_map(|p| Some(p["start"].as_f64()? + p["first_output_seconds"].as_f64()?));
            sample["stages"][name]["first_token_seconds"] =
                json!(first_start.zip(first_output).map(|(a, b)| b - a));
        }
        let duration = sample["audio_seconds"].as_f64().filter(|n| *n > 0.);
        if let (Some(total), Some(audio)) = (sample["generation_seconds"].as_f64(), duration) {
            sample["rtf"] = json!(total / audio);
        }
        if sample["ar_seconds"].is_null() {
            let ar: Option<f64> = STAGES
                .iter()
                .map(|s| sample["stages"][s]["seconds"].as_f64())
                .sum();
            sample["ar_seconds"] = json!(ar);
        }
        for (field, event) in [
            ("dit_seconds", "dit"),
            ("decoder_seconds", "decoder"),
            ("condition_seconds", "dit_condition"),
        ] {
            if sample[field].is_null() {
                sample[field] = json!(window_seconds(sample, event));
            }
        }
        if serial_whole {
            let parts: Option<f64> = ["ar_seconds", "dit_seconds", "decoder_seconds"]
                .iter()
                .map(|k| sample[k].as_f64())
                .sum();
            // Conditioning may overlap AR. It remains in the residual unless the backend
            // already includes it in DiT. Omit a breakdown if the measured stages overlap.
            if let (Some(total), Some(parts)) = (sample["generation_seconds"].as_f64(), parts)
                && total >= parts
            {
                sample["other_seconds"] = json!(total - parts);
            }
        }
    }
    let ok: Vec<_> = samples.iter().filter(|s| s["status"] == "ok").collect();
    let mut metrics = json!({"version":2});
    for field in [
        "audio_seconds",
        "generation_seconds",
        "first_pcm_seconds",
        "rtf",
        "ar_seconds",
        "dit_seconds",
        "condition_seconds",
        "decoder_seconds",
        "other_seconds",
        "playback_wait_seconds",
        "export_seconds",
    ] {
        metrics[field] = distribution(ok.iter().filter_map(|s| s[field].as_f64()).collect());
    }
    for stage in STAGES {
        metrics[stage] = distribution(
            ok.iter()
                .filter_map(|s| s["stages"][stage]["tok_s"].as_f64())
                .collect(),
        );
        for key in ["tokens", "seconds", "first_token_seconds"] {
            metrics["ar_stages"][stage][key] = distribution(
                ok.iter()
                    .filter_map(|s| s["stages"][stage][key].as_f64())
                    .collect(),
            );
        }
    }
    if let Some(rtf) = metrics["rtf"]["mean"].as_f64().filter(|x| *x > 0.) {
        metrics["speed"] = json!(1. / rtf);
        metrics["inverse_rtf"] = json!({"mean":1./rtf,"n":metrics["rtf"]["n"],
            "sd":metrics["rtf"]["sd"].as_f64().map(|sd|sd/(rtf*rtf))});
    }
    row["statistics"] = metrics;
}

pub fn enrich(report: &mut Value) {
    for row in report["rows"].as_array_mut().into_iter().flatten() {
        if row["statistics"]["version"] != 2 {
            measure_row(row);
        }
    }
}

pub fn num(n: Option<f64>, digits: usize) -> String {
    n.map_or_else(|| "—".to_owned(), |n| format!("{n:.digits$}"))
}

pub fn stat(row: &Value, field: &str, digits: usize) -> String {
    let metric = &row["statistics"][field];
    let mean = num(metric["mean"].as_f64(), digits);
    match metric["sd"].as_f64() {
        Some(sd) => format!("{mean} ± {sd:.digits$}"),
        None => mean,
    }
}

pub fn name(row: &Value) -> String {
    format!(
        "{} · {} {} · {} ×{}",
        row["model"].as_str().unwrap_or("Flash"),
        // "pytorch" is the vLLM language model with the PyTorch audio models.
        match row["backend"].as_str() {
            Some("pytorch") => "vLLM + PyTorch",
            Some(backend) => backend,
            None => "—",
        },
        row["precision"].as_str().unwrap_or("—"),
        match row["mode"].as_str() {
            Some("stream") => "流式",
            Some("whole") => "整曲",
            _ => "—",
        },
        row["concurrency"]
    )
}

fn safe(s: &str) -> String {
    s.replace('|', "\\|").replace(['\r', '\n'], " ")
}

pub fn markdown(report: &Value) -> String {
    let rows = report["rows"]
        .as_array()
        .map(Vec::as_slice)
        .unwrap_or_default();
    let count = report["suite"]["samples"].as_array().map_or(0, Vec::len);
    let reference = report["id"] == "reference";
    let device = &report["device"];
    let mut out = String::from("# ACE Music 性能评测\n\n");
    let suite = report["suite"]["name"]
        .as_str()
        .unwrap_or("v1 固定时长样本");
    let _ = writeln!(
        out,
        "{} · {} GiB RAM · {} · 报告 `{}` · {}\n",
        device["gpu"]["name"].as_str().unwrap_or("设备待识别"),
        num(device["ram_mib"].as_f64().map(|n| n / 1024.), 1),
        suite,
        report["id"].as_str().unwrap_or("—"),
        report["status"].as_str().unwrap_or("—")
    );
    if reference {
        out.push_str("参考实测：每种配置独立运行十首，AR 并发为 1。\n\n");
    } else {
        let _ = writeln!(
            out,
            "已记录 {} / {} 个样本。系统 {}，代码修订 {}。\n",
            report["completed_samples"],
            report["total_samples"],
            device["os_version"].as_str().unwrap_or("—"),
            device["revision"].as_str().unwrap_or("—")
        );
    }
    if let Some(stream) = rows.iter().find(|r| {
        r["status"] == "ok"
            && r["mode"] == "stream"
            && r["concurrency"] == 1
            && r["statistics"]["first_pcm_seconds"]["n"] == count
    }) {
        let _ = writeln!(
            out,
            "{} 平均生成 {} 秒音频，{} 秒听到首段，{} 秒完成整曲。",
            name(stream),
            stat(stream, "audio_seconds", 1),
            stat(stream, "first_pcm_seconds", 1),
            stat(stream, "generation_seconds", 1)
        );
        if let Some(whole) = rows.iter().find(|r| {
            r["status"] == "ok"
                && r["mode"] == "whole"
                && r["concurrency"] == 1
                && r["backend"] == stream["backend"]
                && r["model"] == stream["model"]
                && r["precision"] == stream["precision"]
        }) {
            let _ = writeln!(
                out,
                "同精度整曲模式平均 {} 秒完成，第一段音频在 {} 秒可播。",
                stat(whole, "generation_seconds", 1),
                stat(whole, "first_pcm_seconds", 1)
            );
        }
        out.push('\n');
    }
    out.push_str("## 完整指标\n\n每格为逐首平均值 ± 样本标准差。RTF 是每首生成耗时除以实际音频时长，越小越快。单曲实时倍速为 1 ÷ 平均 RTF。整批倍速以所有成功音频的总时长除以整组墙钟时间。\n\n");
    out.push_str("| 配置 | 完成 | 实际音频 s | 生成 s | 首段可播 s | RTF | 单曲倍速 | 整批倍速 | 物理峰值和 GiB | 全设备峰值 GiB | 加载前 GiB | 峰值增量 GiB |\n|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|\n");
    for row in rows.iter().filter(|r| {
        r["statistics"]["generation_seconds"]["n"]
            .as_u64()
            .unwrap_or(0)
            > 0
    }) {
        let m = &row["memory"];
        let _ = writeln!(
            out,
            "| {} | {}/{count} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} |",
            name(row),
            row["statistics"]["generation_seconds"]["n"],
            stat(row, "audio_seconds", 1),
            stat(row, "generation_seconds", 1),
            stat(row, "first_pcm_seconds", 1),
            stat(row, "rtf", 3),
            stat(row, "inverse_rtf", 2),
            num(row["summary"]["realtime"].as_f64(), 2),
            num(
                m["process_lifetime_peak_sum_mib"]
                    .as_f64()
                    .map(|n| n / 1024.),
                2
            ),
            num(
                m["peak_device_used_mib"]
                    .as_f64()
                    .or(m["device_used_mib"].as_f64())
                    .map(|n| n / 1024.),
                2
            ),
            num(m["baseline_device_used_mib"].as_f64().map(|n| n / 1024.), 2),
            num(m["device_peak_increase_mib"].as_f64().map(|n| n / 1024.), 2)
        );
    }
    out.push_str("\n## 各阶段与资源\n\n三阶段速度为单请求 tok/s 的平均值 ± 标准差。整批的阶段吞吐和实际分组另列。流式和多路任务的阶段会重叠，阶段耗时不能直接相加。\n\n");
    out.push_str("| 配置 | Plan tok/s | ABC tok/s | 音乐 tok/s | LM s | DiT s | 解码 s | 整曲其余 s |\n|---|---:|---:|---:|---:|---:|---:|---:|\n");
    for row in rows.iter().filter(|r| r["statistics"].is_object()) {
        let _ = writeln!(
            out,
            "| {} | {} | {} | {} | {} | {} | {} | {} |",
            name(row),
            stat(row, "plan", 1),
            stat(row, "abc", 1),
            stat(row, "music", 1),
            stat(row, "ar_seconds", 1),
            stat(row, "dit_seconds", 1),
            stat(row, "decoder_seconds", 1),
            stat(row, "other_seconds", 1)
        );
    }
    if let Some(baseline) = report["comparison"]["id"].as_str() {
        let _ = writeln!(out, "\n## 对比历史报告\n\n基线 `{}`。\n", safe(baseline));
        if report["comparison"]["compatible"] == true {
            out.push_str("| 配置 | 整批倍速变化 % | Plan / ABC / 音乐吞吐变化 tok/s | 进程 RSS 变化 MiB | 净显存峰值变化 MiB |\n|---|---:|---|---:|---:|\n");
            for row in rows.iter().filter(|r| r["delta_stage_tok_s"].is_object()) {
                let rates = STAGES
                    .map(|k| num(row["delta_stage_tok_s"][k].as_f64(), 1))
                    .join(" / ");
                let _ = writeln!(
                    out,
                    "| {} | {} | {} | {} | {} |",
                    name(row),
                    num(row["delta_realtime_percent"].as_f64(), 1),
                    rates,
                    num(row["delta_worker_rss_mib"].as_f64(), 1),
                    num(row["delta_device_peak_increase_mib"].as_f64(), 1)
                );
            }
        } else {
            out.push_str("两次使用的样本或采样参数不同，无法计算配置间差值。\n");
        }
    }
    out.push_str("\n## 测量条件\n\n");
    if let Some(digest) = device["python_source_sha256"].as_str() {
        let _ = writeln!(out, "推理代码 SHA-256 `{digest}`。\n");
    }
    for (key, title) in [("ar_environment", "AR"), ("audio_environment", "音频")] {
        let env = &device[key];
        if let Some(packages) = env["packages"].as_object() {
            let versions = packages
                .iter()
                .filter_map(|(name, version)| Some(format!("{name} {}", version.as_str()?)))
                .collect::<Vec<_>>()
                .join("，");
            let _ = writeln!(
                out,
                "{title} 环境使用 Python {}。{}。\n",
                env["python"].as_str().unwrap_or("—"),
                versions
            );
        }
    }
    match report["suite"]["duration_policy"].as_str() {
        Some("model") if !reference => {
            let _ = writeln!(out, "参考曲目选定 {count} 首，沿用原歌词与种子，由模型决定时长。Flash 使用 Plan → ABC → 音乐 token。\n");
        },
        Some("model") => out.push_str("参考曲目固定十首含八首人声、两首纯音乐。按原始序号固定种子，只给描述与歌词，由模型决定歌曲时长。Flash 运行 Plan → ABC → 音乐 token，音乐 token 为 25 Hz，ACE-Step 1.5 为 5 Hz。同一 token/s 对应的音频长度不同。\n\n"),
        _=>out.push_str("此历史样本集为每首指定时长。样本、种子和输入见同一报告的 JSON。\n\n"),
    }
    out.push_str("加载、预热与导出单独计时。单曲倍速的标准差由 RTF 按一阶误差传播估计。Mac 物理峰值和是各模型进程自启动以来的物理 footprint 峰值之和，包含 Metal 分配。共享同一套进程的配置可能继承早先的峰值。RSS 为进程驻留内存，设备读数涵盖其他程序。缺测以横线表示。\n\n");
    if reference {
        out.push_str("Flash 各档精度指 LM。acestep.cpp 使用 Metal、8 步 turbo。Q8_0 与 BF16 指 DiT，两组均加载 4B Q8_0 LM。其 CoT 与音乐 token 速度只计解码时间。\n\n");
    }
    if let Some(cases) = report["suite"]["samples"].as_array() {
        out.push_str("| 样本 | 原序号 | 语言 | seed |\n|---|---:|---|---:|\n");
        for case in cases {
            let _ = writeln!(
                out,
                "| {} | {} | {} | {} |",
                case["id"].as_str().unwrap_or("—"),
                case["index"]
                    .as_u64()
                    .map_or_else(|| "—".into(), |n| n.to_string()),
                case["language"]
                    .as_str()
                    .unwrap_or(if case["kind"] == "instrumental" {
                        "纯音乐"
                    } else {
                        "—"
                    }),
                case["seed"]
            );
        }
        out.push('\n');
    }
    out.push_str("## 各配置逐首记录\n\n");
    for row in rows {
        let _ = writeln!(out, "### {}\n", name(row));
        let _ = writeln!(
            out,
            "状态 {}。{}\n",
            row["status"].as_str().unwrap_or("—"),
            safe(row["reason"].as_str().unwrap_or(""))
        );
        if row["swaps"] == true {
            out.push_str("本次发生内存换页。\n\n");
        }
        let config = &row["configuration"];
        let memory = &row["memory"];
        let summary = &row["summary"];
        if row["statistics"]["ar_stages"].is_object() {
            out.push_str("| AR 阶段 | 每首 token 数 | 每首阶段耗时 s | 阶段首 token s | 单请求 tok/s |\n|---|---:|---:|---:|---:|\n");
            for (stage, title) in [("plan", "Plan"), ("abc", "ABC"), ("music", "音乐 token")] {
                let values = &row["statistics"]["ar_stages"][stage];
                let _ = writeln!(
                    out,
                    "| {} | {} | {} | {} | {} |",
                    title,
                    num(values["tokens"]["mean"].as_f64(), 1),
                    num(values["seconds"]["mean"].as_f64(), 2),
                    num(values["first_token_seconds"]["mean"].as_f64(), 3),
                    stat(row, stage, 1)
                );
            }
            out.push('\n');
        }
        if config.is_object() {
            if let Some(parts) = config["peak_footprint_mib"].as_object() {
                let peaks = parts
                    .iter()
                    .map(|(name, mib)| {
                        format!(
                            "`{}` {} GiB",
                            safe(name),
                            num(mib.as_f64().map(|n| n / 1024.), 2)
                        )
                    })
                    .collect::<Vec<_>>()
                    .join("，");
                let _ = writeln!(out, "进程物理峰值为 {peaks}。\n");
            }
            if let (Some(lm), Some(dit)) = (config["lm"].as_str(), config["dit"].as_str()) {
                let _ = writeln!(out, "LM `{}`，DiT `{}`。\n", safe(lm), safe(dit));
            }
            let _ = writeln!(
                out,
                "服务就绪 {} s，加载 {} s，预热 {} s。进程 RSS 峰值 {} MiB，同时采样的物理占用峰值 {} MiB。\n",
                num(config["service_ready_seconds"].as_f64(), 1),
                num(config["load_seconds"].as_f64(), 1),
                num(config["warmup_seconds"].as_f64(), 1),
                num(memory["worker_rss_mib"].as_f64(), 1),
                num(memory["worker_footprint_mib"].as_f64(), 1)
            );
        }
        if summary["wall_seconds"].is_number() {
            let _ = writeln!(
                out,
                "实际分组 {}，整组生成 {} s，AR 完成 {} s，AR 吞吐 {} tok/s。三个阶段的整组吞吐依次为 {} / {} / {} tok/s。\n",
                row["groups"],
                num(summary["wall_seconds"].as_f64(), 1),
                num(summary["ar_batch_seconds"].as_f64(), 1),
                num(summary["ar_batch_tok_s"].as_f64(), 1),
                num(summary["stages"]["plan"]["tok_s"].as_f64(), 1),
                num(summary["stages"]["abc"]["tok_s"].as_f64(), 1),
                num(summary["stages"]["music"]["tok_s"].as_f64(), 1)
            );
        }
        let Some(samples) = row["samples"].as_array().filter(|a| !a.is_empty()) else {
            continue;
        };
        out.push_str("| 样本 | 状态 | 音频 s | 生成 s | 首段 s | RTF | Plan / ABC / 音乐 tok/s | DiT s | 解码 s | 播放等待 s | 导出 s |\n|---|---|---:|---:|---:|---:|---|---:|---:|---:|---:|\n");
        for s in samples {
            let rates = STAGES
                .map(|k| num(s["stages"][k]["tok_s"].as_f64(), 1))
                .join(" / ");
            let _ = writeln!(
                out,
                "| {} | {} {} | {} | {} | {} | {} | {} | {} | {} | {} | {} |",
                s["id"].as_str().unwrap_or("—"),
                s["status"].as_str().unwrap_or("—"),
                safe(s["reason"].as_str().unwrap_or("")),
                num(s["audio_seconds"].as_f64(), 1),
                num(s["generation_seconds"].as_f64(), 1),
                num(s["first_pcm_seconds"].as_f64(), 1),
                num(s["rtf"].as_f64(), 3),
                rates,
                num(s["dit_seconds"].as_f64(), 1),
                num(s["decoder_seconds"].as_f64(), 1),
                num(s["playback_wait_seconds"].as_f64(), 1),
                num(s["export_seconds"].as_f64(), 1)
            );
        }
        out.push('\n');
    }
    if let Some(pending) = report["pending"].as_array() {
        out.push_str("## 待测\n\n");
        for item in pending {
            let device = report["devices"]
                .as_array()
                .into_iter()
                .flatten()
                .find(|d| d["id"] == item["device"]);
            let _ = writeln!(
                out,
                "- {} · {} {}",
                item["model"].as_str().unwrap_or("—"),
                device.and_then(|d| d["name"].as_str()).unwrap_or("—"),
                device.and_then(|d| d["memory"].as_str()).unwrap_or("")
            );
        }
    }
    if let Some(error) = report["error"].as_str() {
        let _ = writeln!(out, "\n运行错误 {}", safe(error));
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn song_distributions_use_each_duration_and_preserve_unmeasured_fields() {
        let mut row = json!({"mode":"stream","concurrency":1,"samples":[
            {"status":"ok","generation_seconds":1,"audio_seconds":2,"stages":{"plan":{"spans":[
                {"start":1,"first_output_seconds":null},{"start":2,"first_output_seconds":0.25}
            ]}}},
            {"status":"ok","generation_seconds":2,"audio_seconds":8},
            {"status":"oom","generation_seconds":999}
        ]});
        measure_row(&mut row);
        let stats = &row["statistics"];
        assert_eq!(stats["rtf"]["mean"], 0.375);
        assert!((stats["rtf"]["sd"].as_f64().unwrap() - 0.125 * 2f64.sqrt()).abs() < 1e-12);
        assert_eq!(stats["inverse_rtf"]["mean"], 1. / 0.375);
        assert_eq!(
            stats["ar_stages"]["plan"]["first_token_seconds"]["mean"],
            1.25
        );
        assert!(stats["ar_stages"]["plan"]["first_token_seconds"]["sd"].is_null());
        assert!(stats["decoder_seconds"].is_null());
    }

    #[test]
    fn reference_contains_the_seven_measured_configurations() {
        let data = reference();
        assert_eq!(data["completed_samples"], 70);
        let rows = data["rows"].as_array().unwrap();
        assert_eq!(rows.len(), 7);
        assert!(rows.iter().all(|row| row["statistics"]["rtf"]["n"] == 10));
        let cpp = rows
            .iter()
            .find(|row| row["backend"] == "acestep.cpp")
            .unwrap();
        assert!(cpp["statistics"]["abc"].is_null());
        assert!(cpp["statistics"]["plan"]["mean"].is_number());
        assert!(cpp["memory"]["process_lifetime_peak_sum_mib"].is_number());
        assert!(cpp["memory"]["device_used_mib"].is_null());
        assert!(markdown(&data).contains("各配置逐首记录"));
    }
}
