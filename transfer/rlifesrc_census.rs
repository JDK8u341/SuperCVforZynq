// Compile against rlifesrc-lib 0.6.1 (serde feature) and serde_json.
// Input is the orbit_split oracle JSON. Report setup and full enumeration
// separately; compare numerical seeds at their original coordinates.
use rlifesrc_lib::{Config, Status};
use serde_json::{json, Value};
use std::{collections::BTreeMap, env, fs::File, time::Instant};

fn main() {
    let args: Vec<String> = env::args().collect();
    let refs: BTreeMap<String, Value> =
        serde_json::from_reader(File::open(&args[1]).unwrap()).unwrap();
    let repeats: usize = args[2].parse().unwrap();
    assert!(repeats > 0);
    let mut results = BTreeMap::new();
    for name in &args[3..] {
        let row=&refs[name];
        let q=&row["query"];
        let grid=q["initial"].as_array().unwrap();
        let mut pins=Vec::new();
        let w=grid[0].as_str().unwrap().len() as i32;
        let h=grid.len() as i32;
        for (y,line) in grid.iter().enumerate() {
            for (x,c) in line.as_str().unwrap().bytes().enumerate() {
                if c!=b'?' {pins.push(json!({"coord":[x,y,0],"state":(c==b'#') as u8}));}
            }
        }
        // Upstream uses a nonempty leading edge for unpinned searches. All
        // comparisons here have explicit pins, disabling that normalization.
        assert!(!pins.is_empty());
        assert_eq!(q["displacement"],json!([0,0]));
        let cfg:Config=serde_json::from_value(json!({"width":w,"height":h,"period":q["period"],
            "rule_string":q["rule"],"known_cells":pins})).unwrap();
        let mut samples=Vec::new();
        for _ in 0..=repeats {
            let start=Instant::now();
            let mut world=cfg.world().unwrap();
            let ready=Instant::now();
            let mut count=0u64;
            let mut minimum=None;
            let mut raw=0u64;
            loop {
                match world.search(None) {
                    Status::Found => (),
                    Status::None => break,
                    other => panic!("incomplete search: {:?}",other),
                }
                raw+=1;
                let mut seed=0u64;
                let mut has_stator=false;
                for y in 0..h {
                    for x in 0..w {
                        if world.get_cell_state((x,y,0)).unwrap().0==1 {
                            seed|=1u64<<(8*y+x);
                            if q["statorless"]==true && world.get_cell_state((x,y,1)).unwrap().0==1 {
                                has_stator=true;
                            }
                        }
                    }
                }
                if !has_stator {
                    count+=1;
                    minimum=Some(minimum.map_or(seed,|m:u64| m.min(seed)));
                }
            }
            let end=Instant::now();
            assert_eq!(json!(count),row["answer"]["count"],"{}",name);
            assert_eq!(json!(minimum),row["answer"]["minimum"],"{}",name);
            samples.push(json!({"count":count,"minimum":minimum,"before_stator_filter":raw,
                "query_ns":(end-start).as_nanos() as u64,
                "search_reduction_ns":(end-ready).as_nanos() as u64}));
        }
        results.insert(name,json!({"sha256":row["sha256"],"first":samples[0],"samples":samples[1..]}));
    }
    println!("{}",serde_json::to_string_pretty(&results).unwrap());
}
