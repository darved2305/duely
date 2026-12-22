import { cx } from '@/lib/cx'

const palettes = [
  'bg-[#c9f2d0] text-[#0f5a27]',
  'bg-[#d9d4fb] text-[#3b2f9e]',
  'bg-[#cfdcfb] text-[#1f3f9a]',
  'bg-[#fbd3a1] text-[#7a3e00]',
  'bg-[#f8cfd6] text-[#8a1f38]',
]

/** The same name always gets the same colour. */
const paletteFor = (name: string) => palettes[[...name].reduce((total, letter) => total + letter.charCodeAt(0), 0) % palettes.length]

const sizes = {
  sm: 'size-6 rounded-md text-[11px]',
  md: 'size-9 rounded-lg text-sm',
  lg: 'size-14 rounded-xl text-xl',
}

export function Avatar({ name, size = 'md' }: { name: string; size?: keyof typeof sizes }) {
  return (
    <span aria-hidden className={cx('inline-flex shrink-0 items-center justify-center font-semibold', sizes[size], paletteFor(name))}>
      {name.charAt(0)}
    </span>
  )
}
