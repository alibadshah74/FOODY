import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { Avatar } from './Avatar'

describe('Avatar', () => {
  it.each([
    ['Ada Lovelace', 'AL'],
    ['', 'FM'],
    [null, 'FM'],
    [undefined, 'FM'],
    [{ name: 'Grace Hopper' }, 'GH'],
    [['Katherine', 'Johnson'], 'KJ'],
    [42, '4'],
  ])('renders safe initials for %s', (name, initials) => {
    render(<Avatar name={name} />)
    const label = typeof name === 'string' && name.length > 0
      ? name
      : name && typeof name === 'object'
        ? /Foody member|Grace Hopper|Katherine Johnson/
        : name !== null && name !== undefined && name !== ''
          ? String(name)
          : 'Foody member'
    expect(screen.getByLabelText(label)).toHaveTextContent(initials)
  })

  it('falls back when an uploaded image cannot be loaded', async () => {
    render(<Avatar src="/invalid-avatar.jpg" name="Asha Rao" />)
    const image = screen.getByRole('img', { name: 'Asha Rao' })
    fireEvent.error(image)
    await waitFor(() => expect(screen.getByLabelText('Asha Rao')).toHaveTextContent('AR'))
  })

  it('resolves relative profile image paths against the API host', () => {
    render(<Avatar src="/media/asha.webp" name="Asha Rao" />)
    expect(screen.getByRole('img', { name: 'Asha Rao' })).toHaveAttribute(
      'src',
      'http://localhost:8000/media/asha.webp',
    )
  })

  it('preserves an absolute Cloudinary profile image URL', () => {
    const cloudinaryUrl = 'https://res.cloudinary.com/foody/image/upload/v1/avatar.webp'
    render(<Avatar src={cloudinaryUrl} name="Asha Rao" />)
    expect(screen.getByRole('img', { name: 'Asha Rao' })).toHaveAttribute('src', cloudinaryUrl)
  })
})

