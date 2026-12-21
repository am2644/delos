import type { Card } from '../../lib/types'
import CatalogCard from './CatalogCard'
import ShowroomCard from './ShowroomCard'

export default function CardRenderer({ card }: { card: Card }) {
  switch (card.type) {
    case 'catalog_card':
      return <CatalogCard item={card.item} />
    case 'showroom_card':
      return <ShowroomCard data={card.data} />
    default:
      return null
  }
}
