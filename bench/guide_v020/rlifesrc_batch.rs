// Compile with rlifesrc-lib 0.6.1 (serde feature) and serde_json.
use rlifesrc_lib::{Config, Status};
use serde_json::{json, Value};
use std::{collections::BTreeMap, env, fs::File, hint::black_box, time::Instant};

fn enumerate(q: &Value) -> Vec<u64> {
    let grid = q["initial"].as_array().unwrap();
    assert_eq!(grid.len(), 8);
    assert_eq!(q["displacement"], json!([0, 0]));
    let period = q["period"].as_u64().unwrap();
    let statorless = q["statorless"].as_bool().unwrap();
    assert!(period == 1 || period == 2);
    assert!(!statorless || period == 2);
    let mut known = Vec::new();
    for (y, line) in grid.iter().enumerate() {
        let text = line.as_str().unwrap();
        assert_eq!(text.len(), 8);
        for (x, c) in text.bytes().enumerate() {
            if c != b'?' {
                known.push(json!({"coord": [x,y,0], "state": (c == b'#') as u8}));
            }
        }
    }
    assert!(!known.is_empty());
    let config: Config = serde_json::from_value(json!({"width":8, "height":8, "period":period,
        "rule_string":q["rule"], "known_cells":known})).unwrap();
    let mut world = config.world().unwrap();
    let mut seeds = Vec::new();
    loop {
        match world.search(None) {
            Status::None => break,
            Status::Found => (),
            status => panic!("incomplete search: {:?}", status),
        }
        let mut seed = 0;
        let mut has_stator = false;
        for y in 0..8 {
            for x in 0..8 {
                if world.get_cell_state((x, y, 0)).unwrap().0 == 1 {
                    seed |= 1u64 << (8*y + x);
                    has_stator |= statorless && world.get_cell_state((x, y, 1)).unwrap().0 == 1;
                }
            }
        }
        if !has_stator {
            seeds.push(seed);
        }
    }
    seeds
}

fn filter(seeds: &[u64], pins: &[(u64, u64)], answers: &mut [(u64, u64)]) {
    for (&(on, off), ans) in black_box(pins).iter().zip(answers) {
        let mut count = 0;
        let mut minimum = u64::MAX;
        for &seed in seeds {
            if seed & on == on && seed & off == 0 {
                count += 1;
                minimum = minimum.min(seed);
            }
        }
        *ans = (count, if count == 0 { 0 } else { minimum });
    }
}

fn main() {
    let args: Vec<_> = env::args().collect();
    let refs: BTreeMap<String, Value> = serde_json::from_reader(File::open(&args[1]).unwrap()).unwrap();
    let repeats: usize = args[2].parse().unwrap();
    assert!(repeats > 0);
    let mut results = BTreeMap::new();
    for (name, row) in refs {
        let rows = row["pins"].as_array().unwrap();
        assert_eq!(rows.len(), 128);
        let pins: Vec<_> = rows.iter().map(|p| (p["on"].as_u64().unwrap(), p["off"].as_u64().unwrap())).collect();
        let expected: Vec<_> = rows.iter().map(|p| (p["count"].as_u64().unwrap(), p["minimum"].as_u64().unwrap_or(0))).collect();
        let mut samples = Vec::new();
        for rep in 0..=repeats {
            let offset = rep % pins.len();
            let start = Instant::now();
            let seeds = enumerate(&row["domain"]);
            let built = Instant::now();
            let ordered: Vec<_> = pins[offset..].iter().chain(&pins[..offset]).copied().collect();
            let mut answers = vec![(0u64, 0u64); pins.len()];
            let ready = Instant::now();
            filter(&seeds, &ordered, &mut answers);
            black_box(&answers);
            let end = Instant::now();
            for (i, &ans) in answers.iter().enumerate() {
                assert_eq!(ans, expected[(i + offset) % pins.len()]);
            }
            if rep > 0 {
                samples.push(json!({"seeds": seeds.len(), "build_ns": (built-start).as_nanos() as u64,
                    "batch_ns": (end-ready).as_nanos() as u64, "build_and_batch_ns": (end-start).as_nanos() as u64}));
            }
        }
        let seeds = enumerate(&row["domain"]);
        let mut answers = vec![(0, 0); pins.len()];
        let mut ordered = pins.clone();
        let mut warm_ns = Vec::new();
        for i in 0..=repeats {
            let start = Instant::now();
            filter(&seeds, &ordered, &mut answers);
            black_box(&answers);
            let elapsed = start.elapsed().as_nanos() as u64;
            for (j, &ans) in answers.iter().enumerate() {
                assert_eq!(ans, expected[(i + j) % pins.len()]);
            }
            if i > 0 { warm_ns.push(elapsed); }
            ordered.rotate_left(1);
        }
        results.insert(name, json!({"rebuild": samples, "warm_batch_ns": warm_ns}));
    }
    println!("{}", serde_json::to_string_pretty(&results).unwrap());
}
