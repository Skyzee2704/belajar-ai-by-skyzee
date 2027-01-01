// Shared by the sign-in page, directory, resource cards and detail pages.
// Step the silhouettes in two-unit pixels to match the pilot and menu sprites.
function Sprite({children}) {
  return <svg className="category-art" viewBox="0 0 32 32" shapeRendering="crispEdges" aria-hidden="true">
    {children}
  </svg>;
}

export const categories = {
  Design: <Sprite>
    <path fill="#b7542b" d="M10 5h12v2h4v4h2v8h-2v2h-8v2h2v4h-2v2H9v-2H5v-4H3V11h2V9h2V7h3z"/>
    <path fill="#ffba65" d="M10 3h12v2h4v4h2v8h-2v2h-9v2h-1v2h2v4H9v-2H5v-4H3V11h2V7h5z"/>
    <path fill="#ffedbc" d="M10 3h12v2H10v2H7v4H5v8H3v-8h2V7h2V5h3z"/>
    <path fill="#ed5b39" d="M10 8h4v4h-4z"/>
    <path fill="#388a9f" d="M17 7h4v4h-4z"/>
    <path fill="#7456ac" d="M7 15h4v4H7z"/>
    <path fill="#492d3b" d="M10 21h4v3h-4zm10-7h4v3h-4z"/>
    <path fill="#ff8737" d="M19 26v-4h2v-4h2v-4h2v-4h2V6h2V3h2v8h-2v4h-2v4h-2v4h-2v3z"/>
    <path fill="#fff2d2" d="M19 22h5v3h-5z"/>
    <path fill="#73d5c1" d="M17 30v-2h2v-3h5v4h-2v1z"/>
  </Sprite>,
  'Video & Animation': <Sprite>
    <path fill="#b24a29" d="M2 10h20v3h2v-2h2V9h4v16h-4v-2h-2v-2h-2v4h-2v2H4v-2H2z"/>
    <path fill="#ff873a" d="M2 9h2V7h16v2h2v14H2zm22 4h2v-2h2V9h2v12h-2v-2h-2v-2h-2z"/>
    <path fill="#ffd18a" d="M4 7h16v2H4v12H2V9h2zm22 4h2V9h2v2h-2v2h-2z"/>
    <path fill="#4b3242" d="M6 11h12v10H6zM6 4h7v3H6z"/>
    <path fill="#fff1c5" d="M10 12h2v2h3v1h2v2h-2v1h-3v2h-2zM6 4h5v2H6z"/>
  </Sprite>,
  Development: <Sprite>
    <path fill="#a5492b" d="M2 7h28v18h-2v2H4v-2H2z"/>
    <path fill="#ff8a37" d="M2 7h2V5h24v2h2v16h-2v2H4v-2H2z"/>
    <path fill="#ffd08a" d="M4 5h24v2H4v16H2V7h2z"/>
    <path fill="#29263c" d="M4 11h24v12H4zM6 7h2v2H6zm4 0h2v2h-2z"/>
    <path fill="#fff1c7" d="M7 13h3v2h2v1h2v2h-2v2h-2v1H7v-2h2v-1h2v-2H9v-1H7z"/>
    <path fill="#ff9b44" d="M16 19h8v2h-8z"/>
  </Sprite>,
  'AI Agent & MCP': <Sprite>
    <path fill="#99839a" d="M15 5h2v6h-2zM1 14h30v8H1zM8 27h16v2H8z"/>
    <path fill="#ff822d" d="M13 2h6v5h-6zM4 11h2V9h20v2h2v14h-2v2H6v-2H4z"/>
    <path fill="#ffcd75" d="M6 9h20v2H8v2H6v10H4V11h2z"/>
    <path fill="#3c2e42" d="M8 13h16v2h2v6h-2v2H8v-2H6v-6h2z"/>
    <path fill="#fff4d2" d="M13 2h3v2h-3zm-3 14h3v4h-3zm9 0h3v4h-3zM12 24h8v2h-8z"/>
  </Sprite>,
  'Games Building': <Sprite>
    <path fill="#af4928" d="M4 10h2V8h20v2h2v4h2v6h1v6h-2v2h-5v-2h-2v-3H10v3H8v2H3v-2H1v-6h1v-6h2z"/>
    <path fill="#ff893a" d="M4 10h2V8h6v2h8V8h6v2h2v4h2v10h-2v2h-4v-2h-2v-3H10v3H8v2H4v-2H2V14h2z"/>
    <path fill="#ffdf9d" d="M4 10h2V8h6v2H6v4H4v8H2v-8h2zm16-2h6v2h-6zM12 10h8v2h-8z"/>
    <path fill="#34243b" d="M8 12h3v3h3v3h-3v3H8v-3H5v-3h3zm14 0h4v4h-4zm-4 5h4v4h-4z"/>
    <path fill="#ffebae" d="M22 12h3v3h-3z"/>
    <path fill="#69d7d2" d="M18 17h3v3h-3z"/>
  </Sprite>,
  Dokumen: <Sprite>
    <path fill="#ba4c28" d="M5 5h22v23h-2v2H5z"/>
    <path fill="#ff9038" d="M5 3h20v24H5z"/>
    <path fill="#ffedbc" d="M9 3h12v2h2v2h2v18H9z"/>
    <path fill="#ffad52" d="M19 3h2v2h2v2h2v2h-6zM12 8h5v2h-5z"/>
    <path fill="#83442f" d="M12 13h10v2H12zm0 4h10v2H12zm0 4h6v2h-6z"/>
    <path fill="#d6c6c0" d="M3 7h5v2H3zm0 6h5v2H3zm0 6h5v2H3zm0 6h5v2H3z"/>
  </Sprite>,
  Marketing: <Sprite>
    <path fill="#ba512e" d="M7 17h6v5h2v4h1v3h-6v-3H9v-4H7z"/>
    <path fill="#ffa347" d="M8 20h4v3h1v3h1v2h-3v-3h-1v-3H8z"/>
    <path fill="#ffebbe" d="M3 11h11V9h4V7h3V5h3v20h-3v-2h-3v-2h-4v-2H3z"/>
    <path fill="#e5ac72" d="M3 17h11v2h4v2h3v-4h2v8h-2v-2h-3v-2h-4v-2H3z"/>
    <path fill="#ff8535" d="M2 12h2v-2h8v10H4v-2H2zm19-8h4v22h-4zM27 14h4v2h-4zm0-6h2V6h2v3h-2v1h-2zm0 12h2v2h2v2h-3v-2h-1z"/>
    <path fill="#ffce75" d="M4 10h8v3H4zM21 4h2v19h-2z"/>
  </Sprite>,
  'Riset & Data': <Sprite>
    <path fill="#b94e2d" d="M3 26h26v3H3zM5 17h5v8H5zm8-4h5v12h-5zm8-4h5v16h-5z"/>
    <path fill="#ff8b34" d="M5 17h4v7H5zm8-4h4v11h-4zm8-4h4v15h-4z"/>
    <path fill="#ffce7b" d="M5 17h5v2H5zm8-4h5v2h-5zm8-4h5v2h-5zM3 26h26v1H3z"/>
    <path fill="#ffedc5" d="M3 12h3v-2h3V8h3V6h6V4h3V2h8v6h-2v2h-2V6h-4v1h-3v2h-6v2H9v2H6v2H3z"/>
  </Sprite>,
  Tool: <Sprite>
    <path fill="#b64d26" d="M3 23h2v-2h2v-2h2v-2h2v-2h2v-2h2V7h2V5h2V3h6v2h-2v2h-2v4h4V9h2V7h2v7h-2v2h-2v2h-6v2h-2v2h-2v2h-2v2h-2v2H9v2H5v-2H3z"/>
    <path fill="#ff963c" d="M3 22h2v-2h2v-2h2v-2h2v-2h2v-2h2l4 4v2h-2v2h-2v2h-2v2h-2v2H9v2H5v-2H3z"/>
    <path fill="#ffedbe" d="M15 7h2V5h2V3h6v2h-2v2h-2v4h4V9h2V7h2v6h-2v2h-2v2h-8v-2h-2zM5 20h2v-2h2v-2h2v-2h2v-2h2v3h-2v2h-2v2H9v2H7v1H5z"/>
    <path fill="#c7a486" d="M17 15h8v-2h2v-2h2v3h-2v2h-2v2h-6v-1h-2z"/>
    <path fill="#49303a" d="M6 23h3v3H6z"/>
  </Sprite>,
  'Make Fun': <Sprite>
    <path fill="#ff812e" d="M3 16v-3h2v-2h2V9h8v7zm13 1h7v8h-2v2h-2v2h-3zM6 20h6v6h-2v2H7v2H2v-5h2v-3h2z"/>
    <path fill="#ffe69c" d="M7 22h3v3H8v2H5v-3h2zM8 16h2v-3h2v-2h2V9h2V7h2V5h4V3h7v7h-2v4h-2v2h-2v2h-2v2h-2v2h-3v2h-3v-2h-2v-2H9v-2H8z"/>
    <path fill="#ff7040" d="M22 3h7v7h-3V8h-2V6h-2zM8 16h2v-2h2v2h2v2h2v2h2v2h-2v2h-3v-2h-2v-2H9v-2H8z"/>
    <path fill="#3a3047" d="M17 10h5v2h2v4h-2v2h-5v-2h-2v-4h2z"/>
    <path fill="#68bfd7" d="M17 12h5v4h-5z"/>
    <path fill="#fff8e0" d="M17 12h2v2h-2zM5 2h2v2h2v2H7v2H5V6H3V4h2zm21 19h2v2h2v2h-2v2h-2v-2h-2v-2h2z"/>
  </Sprite>,
  'Bug Bounty': <Sprite>
    <path fill="#b04c29" d="M3 7h6V5h4V3h6v2h4v2h6v11h-2v4h-2v2h-2v2h-3v2h-2v2h-4v-2h-2v-2H9v-2H7v-2H5v-4H3z"/>
    <path fill="#ff903a" d="M3 6h6V4h4V2h6v2h4v2h6v10h-2v4h-2v2h-2v2h-3v2h-2v2h-4v-2h-2v-2H9v-2H7v-2H5v-4H3z"/>
    <path fill="#ffda88" d="M3 6h6V4h4V2h6v2h4v2h6v2h-6V6h-4V4h-6v2H9v2H5v8H3z"/>
    <path fill="#493041" d="M7 10h4V8h3V6h4v2h3v2h4v6h-2v4h-3v2h-3v2h-2v-2h-3v-2H9v-4H7z"/>
    <path fill="#fff2c8" d="M10 14h3v2h2v-2h2v-2h2v-2h3v4h-2v2h-2v2h-2v2h-3v-2h-2v-2h-1z"/>
  </Sprite>,
};
