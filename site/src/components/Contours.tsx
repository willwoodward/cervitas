import svg from '../assets/contours.svg?raw'

/** The animated contour map of Northern Ireland from the design (viewBox 405 60 1072 880). */
export default function Contours() {
  return <div aria-hidden="false" style={{ width: '100%' }} dangerouslySetInnerHTML={{ __html: svg }} />
}

/** Project lat/lng into the contour map's box, as percentages. */
export function contourXY(lat: number, lng: number): [number, number] {
  const x = (lng + 8.18) * 370.3 + 430, y = (55.31 - lat) * 640 + 85
  return [((x - 405) / 1072) * 100, ((y - 60) / 880) * 100]
}
