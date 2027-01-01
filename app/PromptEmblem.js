// Original 32px sprites. Leave the canvas transparent against the menu.
const art = {
  'review-produk': <>
    <path fill="#ffc475" d="M10 4h2V2h8v2h2v6h-3V5h-6v5h-3z"/>
    <path fill="#b64220" d="M5 9h22v6h1v7h1v7H3v-7h1v-7h1z"/>
    <path fill="#ff8538" d="M5 9h19v7h1v11H4v-6h1z"/>
    <path fill="#ffbf63" d="M5 9h22v2H7v13H5z"/>
    <path fill="#792e24" d="M10 11h3v2h-3zm9 0h3v2h-3zM11 16h10v2h2v6h-2v2H11v-2H9v-6h2z"/>
    <path fill="#fff2bf" d="M14 17h2v1h2v2h2v1h-2v2h-2v1h-2z"/>
  </>,
  foto: <>
    <path fill="#8daacb" d="M2 10h3V8h6V5h11v3h6v2h2v16h-2v2H4v-2H2z"/>
    <path fill="#ffecbf" d="M3 10h9V7h9v3h7v5H3z"/>
    <path fill="#ff8038" d="M5 7h5v3H5zm18 4h4v2h-4z"/>
    <path fill="#425676" d="M2 14h28v10H2z"/>
    <path fill="#17192e" d="M13 10h7v2h3v3h2v7h-2v3h-3v2h-7v-2h-3v-3H8v-7h2v-3h3z"/>
    <path fill="#67b9f5" d="M13 13h7v2h2v7h-2v2h-7v-2h-2v-7h2z"/>
    <path fill="#28396f" d="M14 15h5v2h1v4h-2v1h-4v-2h-1v-4h1z"/>
    <path fill="white" d="M12 15h4v3h-4zm6 5h2v2h-2z"/>
    <path fill="#ffd457" d="M26 1h2v3h3v2h-3v3h-2V6h-3V4h3z"/>
  </>,
  jualan: <>
    <path fill="#d59254" d="M5 3h18v3h3v23H5z"/>
    <path fill="#ffefbd" d="M4 3h16v6h5v18H4z"/>
    <path fill="#ffae52" d="M20 3h2v2h2v2h2v3h-6z"/>
    <path fill="#955035" d="M7 8h9v2H7zm0 5h13v2H7zm0 4h9v2H7zm0 4h6v2H7z"/>
    <path fill="#1d2337" d="M14 28v-6h2v-2h2v-2h2v-2h2v-2h2v-2h2v-2h4v2h2v4h-2v2h-2v2h-2v2h-2v2h-2v2h-2v2z"/>
    <path fill="#49c6a9" d="M16 26v-4h2v-2h2v-2h2v-2h2v-2h2v2h2v2h-2v2h-2v2h-2v2h-2v2z"/>
    <path fill="#ff865a" d="M26 12h4v4h-2v-2h-2z"/>
    <path fill="#ffe28a" d="M16 23h3v3h-3z"/>
  </>,
  'foto-video': <>
    <path fill="#7763b7" d="M1 4h23v18H1z"/>
    <path fill="#e4d9ff" d="M3 6h19v14H3z"/>
    <path fill="#7fc9dc" d="M5 8h15v10H5z"/>
    <path fill="#ffdf75" d="M7 9h4v4H7z"/>
    <path fill="#39637d" d="M5 16h2v-2h3v2h2v-3h2v-2h3v3h3v4H5z"/>
    <path fill="#342a53" d="M13 15h18v13H13z"/>
    <path fill="#b198f8" d="M12 15h19v12H12z"/>
    <path fill="#584689" d="M14 17h15v8H14z"/>
    <path fill="#fff1b8" d="M19 17h2v1h2v2h3v2h-3v2h-2v1h-2z"/>
    <path fill="#ffab55" d="M4 24h6v2H4zm3 4h9v2H7z"/>
  </>,
  film: <>
    <path fill="#d6c5b3" d="M3 12h26v16H3z"/>
    <path fill="#39364e" d="M5 15h22v11H5z"/>
    <path fill="#fff1d0" d="M2 8h5V7h5V6h5V5h5V4h5v5h-5v1h-5v1h-5v1H7v1H2z"/>
    <path fill="#46445b" d="M6 7h4v2h2v3H8v-2H6zm10-2h4v2h2v3h-4V8h-2z"/>
    <path fill="#ff8455" d="M3 13h26v5H3z"/>
    <path fill="#ffe1af" d="M5 16h2v-3h4v2H9v3H5zm9 0h2v-3h4v2h-2v3h-4zm9 0h2v-3h3v2h-1v3h-4zM7 20h13v2H7zm0 3h7v1H7z"/>
  </>,
  riset: <>
    <path fill="#419681" d="M3 4h18v2h3v22H3V26H1V6h2z"/>
    <path fill="#83e3bb" d="M4 4h16v17H4z"/>
    <path fill="#ffedc9" d="M4 23h18v3H4zM7 8h10v2H7zm0 4h6v2H7z"/>
    <path fill="#282236" d="M16 10h8v2h2v2h2v8h-2v2h2v2h2v2h2v3h-5v-2h-2v-2h-2v-2h-7v-2h-3v-2h-1v-7h2v-2h2z"/>
    <path fill="#ffc665" d="M16 12h8v2h2v7h-2v2h-8v-2h-2v-7h2zm8 12h2v2h2v2h2v2h-3v-2h-2v-2h-1z"/>
    <path fill="#527799" d="M17 14h6v2h1v4h-2v1h-5v-2h-1v-4h1z"/>
    <path fill="#defbfa" d="M17 15h4v2h-2v2h-2z"/>
  </>,
  visual: <>
    <path fill="#ffab52" d="M14 2h4v22h2v2h3v3h-4v-2h-2v-2h-2v2h-2v2H9v-3h3v-2h2z"/>
    <path fill="#f1cb91" d="M4 6h24v16H4z"/>
    <path fill="#fff0cb" d="M5 7h22v13H5z"/>
    <path fill="#ff8f42" d="M2 4h28v4H2zm1 17h26v2H3zM8 14h4v5H8z"/>
    <path fill="#7e68c2" d="M14 11h4v8h-4z"/>
    <path fill="#269c91" d="M20 9h4v10h-4z"/>
  </>,
};

export default function PromptEmblem({ slug }) {
  return <svg className="prompt-emblem" viewBox="0 0 32 32" aria-hidden="true" shapeRendering="crispEdges">
    {art[slug] ?? art.visual}
  </svg>;
}
