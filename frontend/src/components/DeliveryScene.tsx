/** Original parcel van, city and route illustration. */
export default function DeliveryScene() {
  return (
    <svg viewBox="0 0 420 232" className="scene" aria-hidden="true">
      <circle cx="210" cy="142" r="116" fill="#cef0e8" />
      <g fill="#fff">
        <path d="M32 81q0-10 13-10a18 18 0 0 1 35 1q15-2 15 9Z" />
        <path d="M215 57q1-8 10-8a15 15 0 0 1 29 0q11 0 12 8Z" />
        <path d="M307 91q2-9 12-9a16 16 0 0 1 31-1q14-1 14 10Z" />
      </g>
      <g fill="#addfd7">
        <path d="M33 187v-66h23V99h28v88M86 187V78h34v109M288 187V112h32v75M325 187v-68h12V98h27v89" />
        <path fill="#8bd2c7" d="M103 187v-60h39V89h25v98M263 187v-50h38v50M311 187v-48h33v48" />
      </g>
      <path
        stroke="#e6faf5"
        strokeWidth="4"
        strokeDasharray="5 6"
        d="M64 107v64m9-64v64m21-85v78m9-78v78m9-78v78m235-57v61m9-61v61m-60-46v50m9-50v50"
      />
      <g stroke="#168c80" strokeWidth="2" fill="none" strokeDasharray="4 6" strokeLinecap="round">
        <path d="M105 93C104 40 180 35 185 61S143 76 164 54C200 15 276 31 290 62" />
      </g>
      <path fill="#0f766e" d="M289 101s-24-24-24-40a24 24 0 1 1 48 0c0 16-24 40-24 40" />
      <circle cx="289" cy="60" r="10" fill="white" />
      <path d="M289 44q12 0 16 12" stroke="#43bbaa" strokeWidth="3" strokeLinecap="round" fill="none" />
      <g fill="#49b3a1">
        <ellipse cx="58" cy="145" rx="14" ry="33" />
        <ellipse cx="76" cy="160" rx="13" ry="21" />
        <ellipse cx="358" cy="145" rx="16" ry="34" />
      </g>
      <path
        d="M58 185v-50m0 18-8-8m8 19 12-15m288 36v-52m0 25 9-14m-9 5-7-9"
        stroke="#116861"
        strokeWidth="2.2"
        fill="none"
      />
      <path
        fill="#0d9488"
        d="M18 187q2-25 23-17 0-17 18-4 20-3 18 21m246 0q11-29 24-12 17-25 26-7 21-6 25 19"
      />
      <rect x="0" y="187" width="420" height="75" fill="#e4f6f1" />
      <path d="M17 187h384" stroke="#80c9bb" strokeWidth="2" strokeLinecap="round" />
      <ellipse cx="212" cy="192" rx="149" ry="9" fill="#99d6ca" />
      <path fill="#154151" d="M94 154h217v25H94z" />
      <rect x="84" y="88" width="149" height="83" rx="7" fill="#fff" stroke="#c1ddd8" strokeWidth="2" />
      <path d="M84 154h149v13q0 4-5 4H89q-5 0-5-5Z" fill="#12a392" />
      <path d="M236 108q0-5 6-5h36q8 0 12 7l22 34v30h-76Z" fill="#0f766e" />
      <path d="M246 112h30q5 0 8 5l14 23h-52Z" fill="#b7e9e8" />
      <path d="M269 112h7q5 0 8 5l14 23h-8Z" fill="#7ec8c9" />
      <path d="M237 161h75v13h-75z" fill="#115e59" />
      <rect x="244" y="146" width="12" height="3" rx="1.5" fill="#d9fbf2" />
      <rect x="302" y="150" width="11" height="8" rx="2" fill="#ffcc72" />
      <rect x="296" y="169" width="20" height="10" rx="3" fill="#243b50" />
      {[131, 269].map((x) => (
        <g key={x}>
          <circle cx={x} cy="176" r="20" fill="#192f43" />
          <circle cx={x} cy="176" r="11" fill="#d8e7ea" />
          <circle cx={x} cy="176" r="5" fill="#698395" />
        </g>
      ))}
      <g stroke="white" strokeWidth="1.8" strokeLinejoin="round" fill="none">
        <path fill="#0f766e" stroke="none" d="M138 110q0-6 6-6h28q6 0 6 6v24q0 7-7 7h-20l-13 6z" />
        <path d="m147 117 11-6 11 6v12l-11 6-11-6zm0 0 11 6 11-6m-11 6v12m-6-21 11 6v5" />
      </g>
      {[
        [49, 169, 38],
        [78, 156, 45],
        [69, 132, 31],
      ].map(([x, y, w]) => (
        <g key={x} transform={`translate(${x} ${y}) scale(${w / 40})`}>
          <path fill="#e89243" d="M0 6 14 0h27v31l-12 5H0Z" />
          <path fill="#ffcc83" d="M0 6 14 0h27L29 6Z" />
          <path fill="#f9b561" d="M0 6h29v30H0Z" />
          <path d="M11 15V6l13-6h6L17 6v9Z" fill="#fff0cd" />
          <path d="M4 30h9" stroke="#995c31" strokeWidth="2" />
        </g>
      ))}
    </svg>
  )
}
