/** Test helpers shared by the page specs. */
import { Project } from './project';

export function fakeProject(change: Partial<Project> = {}): Project {
  return {
    workspace: 'C:/proj',
    settings: {
      footage_dir: null, default_caption: '', clip_min: 1, clip_max: 10, use_ai: true, target_clips: 200,
      fetch: { categories: ['Videos of waterfalls'], max_videos: 20, max_mb: 500 },
      export: { name: 'dataset', profile: 'wan21', custom: {} },
    },
    footage: {
      dir: 'C:/proj/footage', exists: true, count: 3, usable: 2, size_mb: 30, licenses: { OWNED: 2, none: 1 },
      videos: [
        { name: 'a.mp4', size_mb: 10, license: 'OWNED', author: 'Me', usable: true, has_caption: true },
        { name: 'b.mp4', size_mb: 10, license: 'CC-BY-SA-3.0', author: 'X', usable: true, has_caption: false },
        { name: 'c.mp4', size_mb: 10, license: null, author: '', usable: false, has_caption: false },
      ],
    },
    run: {
      clips: 40, sources: 10, kept: 15, needs_check: 3, accepted: 4, rejected: 1, ready_to_export: 12, captioned: 15,
      reasons: { duplicate: 12, low_aesthetic: 9, static: 4 },
      estimate: { keep_rate: 0.375, kept_per_video: 1.5, raw_videos_needed: 134 },
    },
    datasets: [{ name: 'dataset', path: 'C:/proj/datasets/dataset', version: 'abc123def456', clips: 12, profile: 'wan21',
                 seconds: 61.2, has_summary: true, updated: 1797500000 }],
    filters: {
      defaults: { min_sharpness: 30, min_motion: 0.002, max_motion: 0.25, min_brightness: 0.08, max_brightness: 0.95,
                  min_aesthetic: 4.5, min_align: 0.2, dup_threshold: 0.95, max_sideways: 0.35, max_text_overlay: 0.003 },
      own: {},
    },
    profiles: {
      wan21: { label: 'Wan 2.1 (musubi-tuner, diffusion-pipe)', fps: 16, mult: 4, min: 17, max: 81, buckets: [[832, 480], [480, 832], [624, 624]] },
      ltx: { label: 'LTX-Video', fps: 24, mult: 8, min: 17, max: 121, buckets: [[768, 512], [512, 768], [640, 640]] },
      generic: { label: 'Keep the source frame rate and size', fps: null, mult: 4, min: 17, max: 81, buckets: null },
    },
    licenses: ['CC0-1.0', 'OWNED', 'PDM'],
    job: null,
    ...change,
  };
}
