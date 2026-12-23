"use client";

import { ok } from "@diyneco/api-client";
import { Button, ErrorNotice } from "@diyneco/shared-ui";
import { useState } from "react";

import { useAction } from "../common";
import { useSession } from "../session";

const TYPES = ["video/mp4", "video/webm"] as const;
const MAX_MB = 30;

/** A short clip of the dish, shown on the tablet, the phone and the public menu (D120). */
export function VideoField({ itemId, videoUrl }: { itemId: string; videoUrl: string | null }) {
  const { api } = useSession();
  const [problem, setProblem] = useState<string | null>(null);
  const path = { params: { path: { item_id: itemId } } };
  const upload = useAction(
    async (file: File) => {
      const target = await ok(
        api.POST("/api/v1/menu/items/{item_id}/video", { ...path, body: { content_type: file.type as (typeof TYPES)[number], size_bytes: file.size } }),
      );
      const res = await fetch(target.upload_url, { method: target.method, headers: target.headers, body: file });
      if (!res.ok) throw new Error("The video could not be uploaded. Try again.");
      return target;
    },
    { success: "Video uploaded." },
  );
  const remove = useAction(() => ok(api.DELETE("/api/v1/menu/items/{item_id}/video", path)), { success: "Video removed." });
  return (
    <div className="sm:col-span-2">
      <p className="mb-1 text-sm font-medium text-ink">Video</p>
      <p className="mb-2 text-xs text-muted">MP4 or WebM, up to {MAX_MB} MB. A clip of 10 to 20 seconds loads quickly; it starts without sound.</p>
      {videoUrl ? <video src={videoUrl} controls muted playsInline preload="metadata" aria-label="Current video" className="mb-2 max-h-48 rounded-lg border border-line bg-black" /> : null}
      <div className="flex flex-wrap items-center gap-4">
        <input
          type="file"
          accept={TYPES.join(",")}
          aria-label="Choose a video"
          className="text-sm"
          disabled={upload.isPending}
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (!file) return;
            if (!(TYPES as readonly string[]).includes(file.type) || file.size > MAX_MB * 1024 * 1024) {
              setProblem(`Choose an MP4 or WebM video of ${MAX_MB} MB or less.`);
              return;
            }
            setProblem(null);
            upload.mutate(file);
          }}
        />
        {upload.isPending ? <span className="text-sm text-muted">Uploading…</span> : null}
        {videoUrl ? <Button type="button" size="sm" variant="ghost" disabled={remove.isPending} onClick={() => remove.mutate(undefined)}>Remove video</Button> : null}
      </div>
      {problem ? <p className="mt-2 text-sm text-crit">{problem}</p> : null}
      <ErrorNotice error={upload.error ?? remove.error} className="mt-2" />
    </div>
  );
}
