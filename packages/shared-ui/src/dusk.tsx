import { useId } from "react";

import { cn } from "./primitives";

/**
 * The picture of every way into Diyneco: a hotel at dusk with its lights on, in the navy and
 * gold of the logo. Drawn here, so it is sharp at any size and is not a photo of a real hotel.
 * Decorative. The hotel stands right of centre, leaving the left of a wide crop for words.
 */

const STARS = [[70, 90, 1.6], [190, 210, 1.1], [300, 70, 1.3], [410, 170, 1.7], [540, 60, 1.1], [640, 200, 1.4], [760, 110, 1.8], [880, 230, 1.1], [960, 70, 1.4], [1080, 160, 1.7], [1150, 60, 1.1], [120, 330, 1.2], [520, 290, 1.1], [1010, 300, 1.2]] as const;
const FRONDS = [-168, -140, -112, -82, -52, -24, 4] as const;
const UPPER = [664, 706, 748, 946, 988, 1030] as const;
const DOORS = [654, 704, 754, 932, 982, 1032] as const;
const POSTS = [632, 684, 734, 786, 912, 962, 1012, 1064] as const;

function Palm({ x, y, h, s, fill }: { x: number; y: number; h: number; s: number; fill: string }) {
  return (
    <g transform={`translate(${x} ${y})`} fill={fill}>
      <path d={`M-5 0C-2 ${-h * 0.4} 6 ${-h * 0.7} 12 ${-h}l6 2C12 ${-h * 0.68} 6 ${-h * 0.4} 6 0z`} />
      <g transform={`translate(15 ${-h}) scale(${s})`}>
        {FRONDS.map((a) => (
          <path key={a} transform={`rotate(${a})`} d="M0 0C22-17 55-15 82 9C54 1 25 3 0 7z" />
        ))}
      </g>
    </g>
  );
}

export function DuskScene({ className, align = "xMaxYMax" }: { className?: string; align?: "xMaxYMax" | "xMidYMax" }) {
  const id = `dusk${useId().replace(/[^a-zA-Z0-9]/g, "")}`;
  const url = (n: string) => `url(#${id}${n})`;
  return (
    <svg viewBox="0 0 1200 900" preserveAspectRatio={`${align} slice`} className={cn("block", className)} aria-hidden focusable="false">
      <defs>
        <linearGradient id={`${id}sky`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#081a3d" />
          <stop offset="0.5" stopColor="#15356b" />
          <stop offset="0.8" stopColor="#58658f" />
          <stop offset="0.93" stopColor="#cf9f78" />
          <stop offset="1" stopColor="#f3cd8f" />
        </linearGradient>
        <radialGradient id={`${id}sun`}>
          <stop offset="0" stopColor="#ffe3ac" stopOpacity="0.95" />
          <stop offset="1" stopColor="#f3c27c" stopOpacity="0" />
        </radialGradient>
        <linearGradient id={`${id}wall`} x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#435683" />
          <stop offset="1" stopColor="#1c3260" />
        </linearGradient>
        <linearGradient id={`${id}lamp`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#ffe9b5" />
          <stop offset="1" stopColor="#efb04e" />
        </linearGradient>
        <linearGradient id={`${id}water`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#7d7690" />
          <stop offset="0.22" stopColor="#264577" />
          <stop offset="1" stopColor="#081a3d" />
        </linearGradient>
        <linearGradient id={`${id}streak`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#ffd98f" stopOpacity="0.75" />
          <stop offset="1" stopColor="#ffd98f" stopOpacity="0" />
        </linearGradient>
      </defs>
      <rect width="1200" height="770" fill={url("sky")} />
      <g fill="#fff" opacity="0.7">{STARS.map(([x, y, r]) => <circle key={x} cx={x} cy={y} r={r} />)}</g>
      <ellipse cx="470" cy="752" rx="430" ry="190" fill={url("sun")} />

      <path d="M0 640L90 622 150 566 330 560 372 604 470 640 560 616 640 640 760 588 900 598 1010 560 1200 616V780H0z" fill="#6f7196" opacity="0.75" />
      <path d="M0 700C130 662 250 676 380 700S620 720 760 684 1040 676 1200 690V790H0z" fill="#3a4b7a" />
      <g fill="#22386a">
        <path d="M206 760l5-52-26-24 4-3 25 20 26-22 4 4-26 25 5 52z" />
        <path d="M122 690c22-26 60-34 92-34s72 8 94 34c-34-9-60-8-92-8s-62 0-94 8z" />
      </g>

      <path d="M1064 640h126v124h-126z" fill="#1a2e5a" />
      <path d="M1050 644l34-44h98l34 44z" fill="#0c1d42" />
      <path d="M628 566h448v198H628z" fill={url("wall")} />
      <path d="M602 572l66-72h368l66 72z" fill="#0e2149" />
      <path d="M602 572l66-72h10l-58 72z" fill="#8a87a3" opacity="0.7" />
      <path d="M784 546l65-68 65 68v218H784z" fill="#33477a" />
      <path d="M768 554l81-86 81 86-9 7-72-75-72 75z" fill="#0b1c40" />
      <circle cx="849" cy="534" r="12" fill={url("lamp")} />
      {UPPER.map((x, i) => (
        <path key={x} d={`M${x} 640v-34a13 13 0 0 1 26 0v34z`} fill={i === 1 || i === 5 ? "#12264f" : url("lamp")} />
      ))}
      <path d="M822 640v-36a27 27 0 0 1 54 0v36z" fill={url("lamp")} />
      <path d="M849 577v63M822 610h54" stroke="#33477a" strokeWidth="3" />
      {DOORS.map((x) => <path key={x} d={`M${x} 764v-76h32v76z`} fill={url("lamp")} />)}
      <path d="M825 764v-60a24 24 0 0 1 48 0v60z" fill="#fff0c9" />
      <path d="M849 680v84" stroke="#b9853a" strokeWidth="2.5" />
      <path d="M1096 764v-54h26v54zM1142 764v-54h26v54z" fill={url("lamp")} />
      <path d="M616 654h472l12 18H604z" fill="#0e2149" />
      <g fill="#b7b3c4">{POSTS.map((x) => <rect key={x} x={x} y="672" width="6" height="92" />)}</g>

      <Palm x={584} y={770} h={214} s={0.95} fill="#0d2048" />
      <Palm x={548} y={772} h={140} s={0.72} fill="#132a58" />
      <Palm x={1128} y={772} h={252} s={1.05} fill="#091938" />
      <path d="M0 760h1200v32H0z" fill="#101f45" />
      <path d="M600 764h600v5H600z" fill="#e2b678" opacity="0.65" />

      <rect y="790" width="1200" height="110" fill={url("water")} />
      {[...DOORS, 1090, 1140].map((x) => <rect key={x} x={x + 4} y="791" width="24" height="84" fill={url("streak")} opacity="0.65" />)}
      <rect x="826" y="791" width="46" height="106" fill={url("streak")} />
      <path d="M300 791h340c-60 16-110 26-170 26s-110-10-170-26z" fill="#ffd98f" opacity="0.4" />
      <g stroke="#0d2149" strokeWidth="2.5" strokeLinecap="round" opacity="0.6">
        <path d="M640 812h120M800 824h150M980 810h130M700 842h180M930 850h160M380 812h110M200 830h170M520 846h110M80 856h150" />
      </g>
    </svg>
  );
}

/** The dusk picture behind words: below them on a phone, beside them on a wide screen. */
export function DuskBackdrop() {
  return (
    <>
      <DuskScene className="absolute inset-x-0 bottom-0 -z-20 h-96 w-full md:h-full" />
      <div className="absolute inset-x-0 bottom-0 -z-10 h-96 bg-gradient-to-b from-night to-transparent to-50% md:inset-y-0 md:right-1/3 md:h-auto md:bg-gradient-to-r md:from-night md:via-night/60 md:to-100%" />
    </>
  );
}
