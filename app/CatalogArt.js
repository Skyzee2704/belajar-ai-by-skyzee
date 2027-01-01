// Supporting illustrations use the same pixel grid as the category icons.
const symbols = {
  home: <>
    <path fill="#ffda98" d="M5 13h22v15H5z"/>
    <path fill="#b85429" d="M2 14h3v-3h3V8h3V5h3V2h4v3h3v3h3v3h3v3h3v4h-6v-3h-4v-3h-8v3H8v3H2zM5 26h22v3H5z"/>
    <path fill="#ff893d" d="M2 13h3v-3h3V7h3V4h3V2h4v2h3v3h3v3h3v3h3v3h-6v-3h-3v-3h-3V7h-4v3h-3v3H8v3H2z"/>
    <path fill="#4a3243" d="M12 18h8v10h-8z"/>
  </>,
  sun: <>
    <path fill="#ffce65" d="M15 2h2v5h-2zM4 8h3v2h2v2H6v-2H4zm19 2h2V8h3v2h-2v2h-3zM8 18v-4h2v-2h3v-2h6v2h3v2h2v5H8z"/>
    <path fill="#ff893d" d="M7 16h18v4H7zm-5 6h28v2H2zm5 5h18v2H7z"/>
    <path fill="#ffeabd" d="M2 19h28v2H2z"/>
  </>,
  sound: <>
    <path fill="#ff913d" d="M2 13h3v6H2zm5-5h3v16H7zm5 3h3v10h-3zm5-8h3v26h-3zm5 6h3v14h-3zm5 3h3v8h-3z"/>
    <path fill="#ffecbc" d="M2 15h28v2H2z"/>
  </>,
  compare: <>
    <path fill="#ffc871" d="M2 5h12v22H2z"/>
    <path fill="#fc8339" d="M18 5h12v22H18z"/>
    <path fill="#5d342c" d="M5 9h6v3H5zm16 0h6v3h-6zM5 16h6v2H5zm16 0h6v2h-6zM5 21h4v2H5zm16 0h4v2h-4z"/>
  </>,
  shirt: <>
    <path fill="#ff8a38" d="M1 9h3V7h3V5h5v3h8V5h5v2h3v2h3v8h-6v12H7V17H1z"/>
    <path fill="#ffe6aa" d="M10 5h3v2h6V5h3v4h-2v2h-8V9h-2zM1 14h6v3H1zm24 0h6v3h-6zM7 25h18v2H7z"/>
    <path fill="#b04b28" d="M7 16h2v9H7zm16 0h2v9h-2zM7 27h18v2H7z"/>
  </>,
  beauty: <>
    <path fill="#ffb453" d="M5 13h12v7H5zM19 6h3V3h2v3h3v2h-3v3h-2V8h-3zm4 10h3v-3h2v3h3v2h-3v3h-2v-3h-3z"/>
    <path fill="#ff775a" d="M7 6h3V4h2V2h3v11H7z"/>
    <path fill="#ac4d39" d="M4 19h14v10H4z"/>
    <path fill="#ffe5bf" d="M4 19h14v2H4zM7 7h2v6H7zm0 15h2v5H7z"/>
  </>,
  folder: <>
    <path fill="#ce5524" d="M2 5h11v2h3v2h13v17H2z"/>
    <path fill="#fff0c8" d="M5 10h21v12H5z"/>
    <path fill="#ff943e" d="M4 13h27v5h-1v5h-1v4H2v-5h1v-5h1z"/>
    <path fill="#ffc86a" d="M4 13h27v2H6v6H5v4H2v-4h1v-4h1z"/>
    <path fill="#853928" d="M18 18h8v2h-8z"/>
  </>,
  grid: <>
    <path fill="#b84a26" d="M3 5h11v10H3zm15 0h11v10H18zM3 19h11v10H3zm15 0h11v10H18z"/>
    <path fill="#ff943f" d="M3 3h11v10H3zm15 0h11v10H18zM3 17h11v10H3z"/>
    <path fill="#ffdc94" d="M3 3h11v2H5v6H3zm15 0h11v2h-9v6h-2zM3 17h11v2H5v6H3zm15 0h11v10H18z"/>
  </>,
  mail: <>
    <path fill="#ba4b27" d="M2 7h28v20H2z"/>
    <path fill="#ff903f" d="M2 7h28v18H2z"/>
    <path fill="#b64e27" d="M2 8h28v3h-3v2h-3v2h-3v2h-3v2h-4v-2h-3v-2H8v-2H5v-2H2z"/>
    <path fill="#fff0c1" d="M2 6h28v3h-3v2h-3v2h-3v2h-3v2h-4v-2h-3v-2H8v-2H5V9H2z"/>
    <path fill="#ffca71" d="M2 23h3v-2h3v-2h3v2H9v2H6v2H2zm28 0h-3v-2h-3v-2h-3v2h2v2h3v2h4z"/>
  </>,
  plane: <>
    <path fill="#ff943e" d="M2 14h4v-2h4v-2h4V8h4V6h4V4h4V2h4v6h-1v5h-1v5h-1v5h-1v5h-4v-2h-3v-2h-3v-2h-2v4h-3v-6H8v-2H4v-2H2z"/>
    <path fill="#fff0bc" d="M2 14h4v-2h4v-2h4V8h4V6h4V4h4V2h4v2h-3v2h-3v2h-3v2h-3v2h-3v2h-3v2h-2v2H4v-2H2z"/>
    <path fill="#b24a2c" d="M10 18h2v-2h3v-2h3v-2h3v-2h2v2h-2v2h-2v2h-2v2h-2v2h2v2h-2v3h-2v2h-2v-6h-1z"/>
  </>,
  check: <>
    <path fill="#c05527" d="M10 4h12v2h4v4h3v14h-3v3h-4v3H10v-3H6v-3H3V10h3V6h4z"/>
    <path fill="#ff9137" d="M10 2h12v2h4v4h3v14h-3v3h-4v3H10v-3H6v-3H3V8h3V4h4z"/>
    <path fill="#ffce78" d="M10 2h12v2H10v2H8v4H5v10H3V8h3V4h4z"/>
    <path fill="#fff7d8" d="M8 14h4v2h2v2h2v-3h2v-3h2V9h4v5h-2v3h-2v3h-2v2h-5v-2h-2v-2H8z"/>
  </>,
  cube: <>
    <path fill="#ff923d" d="M3 8h4V6h4V4h3V2h4v2h3v2h4v2h4v16h-4v2h-4v2h-3v2h-4v-2h-3v-2H7v-2H3z"/>
    <path fill="#ba5027" d="M17 16h4v-2h4v-2h4v12h-4v2h-4v2h-3v2h-1z"/>
    <path fill="#ffcf76" d="M3 8h4V6h4V4h3V2h4v2h3v2h4v2h4v3h-4v2h-4v2H11v-2H7v-2H3z"/>
    <path fill="#ffedbf" d="M3 9h4v2h4v2h4v2h2v-2h4v-2h4V9h4v2h-4v2h-4v2h-4v15h-2V15h-4v-2H7v-2H3z"/>
  </>,
};

export default function CatalogArt({name}) {
  return <svg viewBox="0 0 32 32" aria-hidden="true" shapeRendering="crispEdges">
    {symbols[name]}
  </svg>;
}
