export interface Niche {
  id: number;
  name: string;
  category: string;
  keywords: string[];
}

export interface Video {
  id: number;
  video_id: string;
  url: string;
  title: string;
  channel_title: string;
  thumbnail_url: string | null;
  published_at: string | null;
  duration_seconds: number | null;
  views: number | null;
  likes: number | null;
  comments: number | null;
  views_per_hour: number | null;
  engagement_rate: number | null;
  relevance: number | null;
  trend_score: number | null;
  meets_relevance: boolean;
  band: "green" | "yellow" | "red" | "unavailable";
  license: string | null;
  rights_status: "TRUE" | "FALSE" | "REVIEW";
  rights_reason: string | null;
  search_keyword: string | null;
}

export interface Provider {
  slug: string;
  name: string;
  website: string;
  api_support: string;
  integration_status: string;
  can_auto_clip: boolean;
  notes: string;
}

export interface Status {
  youtube_api: string;
  oauth: string;
  channels: number;
  auto_publish: { enabled: boolean; paused: boolean; blockers: string[] };
  last_sync_utc: string | null;
  last_sync_status: string | null;
  last_sync_message: string | null;
  quota: { search_calls: number; search_budget: number; search_hard_limit_documented: number; resets_at: string };
  providers: Provider[];
}

export interface Clip {
  id: number;
  title: string;
  source_title: string;
  source_url: string;
  provider: string;
  status: string;
  preview_url: string | null;
  duration_seconds: number | null;
  provider_score: number | null;
  metadata: {
    title: string;
    description: string;
    hashtags: string[];
    tags: string[];
    category_id: string;
    privacy: "public" | "unlisted" | "private";
    made_for_kids: boolean;
    video_type: "short" | "long";
    trim_start: number | null;
    trim_end: number | null;
    scheduled_at: string | null;
  } | null;
}

export interface Channel {
  id: number;
  title: string;
  youtube_channel_id: string;
  authorization: string;
}

export interface PublishJob {
  id: number;
  clip_title: string;
  channel: string;
  trigger: string;
  status: string;
  progress_pct: number;
  error: string | null;
  youtube_url: string | null;
}

export interface ClipJob {
  id: number;
  video_title: string;
  provider: string;
  status: string;
  attempts: number;
  last_error: string | null;
  provider_job_id: string | null;
}

export interface TrendPoint {
  keyword: string;
  captured_at: string;
  video_count: number;
  avg_views_per_hour: number | null;
  avg_engagement_rate: number | null;
  avg_trend_score: number | null;
  new_uploads_24h: number | null;
}
