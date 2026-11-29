// Time the public library without process startup. Each sample creates a fresh
// search world, solves it, then formats the first solution as upstream RLE.
use rlifesrc_lib::{Config, Status};
use std::time::Instant;

fn main() {
    let path = std::env::args().nth(1).expect("configuration JSON");
    let repeats: usize = std::env::args().nth(2).expect("samples").parse().unwrap();
    let config: Config = serde_json::from_reader(std::fs::File::open(path).unwrap()).unwrap();
    let mut samples = Vec::new();
    for _ in 0..repeats {
        let start = Instant::now();
        let mut world = config.world().unwrap();
        let ready = Instant::now();
        let rle = match world.search(None) {
            Status::Found => Some(world.rle_gen(0)),
            Status::None => None,
            status => panic!("search stopped without a proof: {:?}", status),
        };
        let finished = Instant::now();
        samples.push(serde_json::json!({
            "total_ns": (finished-start).as_nanos() as u64,
            "search_rle_ns": (finished-ready).as_nanos() as u64,
            "rle": rle
        }));
    }
    println!("{}", serde_json::to_string(&samples).unwrap());
}
