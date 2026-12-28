// The G-PUGGs mascot. Drawn for this project as plain shapes, so it stays sharp at any size.
const FUR = '#e3c08a', SHADE = '#cda36a', DARK = '#7d5638', DEEP = '#54372a', NIGHT = '#33211b', TONGUE = '#f08d97'

/** The head alone, centered on 0,0 and about 120 wide. */
function Head() {
  return (
    <g>
      <path d="M-44-34C-62-40-72-22-67-2-65 7-55 7-51-2L-36-26Z" fill={DARK} />
      <path d="M44-34C62-40 72-22 67-2 65 7 55 7 51-2L36-26Z" fill={DARK} />
      <path d="M0-47C36-47 55-24 57 4 59 34 36 50 0 50S-59 34-57 4C-55-24-36-47 0-47Z" fill={FUR} />
      <path d="M-52 22C-40 44-18 50 0 50S40 44 52 22C46 34 22 41 0 41S-46 34-52 22Z" fill={SHADE} />
      <path d="M-15-38Q0-29 15-38M-10-29Q0-22 10-29" fill="none" stroke={SHADE} strokeWidth="4" strokeLinecap="round" />
      <ellipse cx="-31" cy="-5" rx="24" ry="25" fill={SHADE} />
      <ellipse cx="31" cy="-5" rx="24" ry="25" fill={SHADE} />
      <ellipse cx="-31" cy="-8" rx="21" ry="22" fill="#fff" />
      <ellipse cx="31" cy="-8" rx="21" ry="22" fill="#fff" />
      <ellipse cx="-37" cy="-5" rx="11" ry="12.5" fill={NIGHT} />
      <ellipse cx="36" cy="-12" rx="11" ry="12.5" fill={NIGHT} />
      <circle cx="-33" cy="-10" r="3.5" fill="#fff" />
      <circle cx="40" cy="-17" r="3.5" fill="#fff" />
      <path d="M4 27H21V37C21 49 4 49 4 37Z" fill={TONGUE} />
      <path d="M12.500 32V40" stroke="#d66f7c" strokeWidth="2" strokeLinecap="round" />
      <path d="M0 0C13 0 17 9 25 17 35 27 25 38 12 34 6 32 2 30 0 26-2 30-6 32-12 34-25 38-35 27-25 17-17 9-13 0 0 0Z" fill={DARK} />
      <path d="M-9 4C-9-2 9-2 9 4 9 10 3 13 0 13S-9 10-9 4Z" fill={NIGHT} />
      <path d="M0 13V26" stroke={DEEP} strokeWidth="2.5" strokeLinecap="round" />
    </g>
  )
}

export const PugHead = ({ size = 32 }: { size?: number }) => (
  <svg width={size} height={size} viewBox="-70 -62 140 124" aria-hidden="true"><Head /></svg>
)

function Fan({ x }: { x: number }) {
  return (
    <g transform={`translate(${x} 232)`}>
      <circle r="21" fill="#1d2338" />
      {[0, 60, 120, 180, 240, 300].map((a) => <path key={a} d="M0-4C7-7 9-13 5-18-2-17-5-11 0-4Z" fill="#93a8ee" transform={`rotate(${a})`} />)}
      <circle r="5" fill="#dfe5fa" />
    </g>
  )
}

/** The whole pug, sitting on a graphics card. */
export const PugOnCard = () => (
  <svg viewBox="0 0 320 276" role="img" aria-label="A wide-eyed pug sitting on a graphics card">
    <path d="M220 150C250 146 258 118 238 112 224 108 218 126 232 130" fill="none" stroke={SHADE} strokeWidth="13" strokeLinecap="round" />
    <path d="M160 92C205 92 232 138 234 180 235 202 214 206 160 206S85 202 86 180C88 138 115 92 160 92Z" fill={FUR} />
    <path d="M160 122C184 122 192 150 190 206H130C128 150 136 122 160 122Z" fill="#f0d7ab" />
    <path d="M92 168C74 172 58 184 58 197 58 207 72 208 86 207L122 206C126 182 112 164 92 168Z" fill={SHADE} />
    <path d="M228 168C246 172 262 184 262 197 262 207 248 208 234 207L198 206C194 182 208 164 228 168Z" fill={SHADE} />
    <path d="M128 140C122 164 124 184 122 196 118 208 148 210 147 198 146 180 150 160 148 142Z" fill={FUR} />
    <path d="M192 140C198 164 196 184 198 196 202 208 172 210 173 198 174 180 170 160 172 142Z" fill={FUR} />
    <path d="M129 199V205M138 199V205M182 199V205M191 199V205M67 198V204M76 199V205M244 199V205M253 198V204" stroke={DARK} strokeWidth="2.5" strokeLinecap="round" />
    <path d="M118 128C134 142 186 142 202 128L198 138C182 152 138 152 122 138Z" fill="#475fae" />
    <circle cx="160" cy="150" r="8" fill="#f2a600" />
    <g transform="translate(160 76) scale(1.22)"><Head /></g>
    <rect x="22" y="206" width="276" height="52" rx="7" fill="#475fae" />
    <rect x="12" y="198" width="8" height="70" rx="2" fill="#9aa0ad" />
    <path d="M60 258H150V266H60Z" fill="#f2a600" />
    <path d="M69 258V266M79 258V266M89 258V266M99 258V266M109 258V266M119 258V266M129 258V266M139 258V266" stroke="#475fae" strokeWidth="2.5" />
    <Fan x={72} /><Fan x={160} /><Fan x={248} />
  </svg>
)
