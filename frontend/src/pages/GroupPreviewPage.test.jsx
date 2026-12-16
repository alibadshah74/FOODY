import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, useLocation } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { GroupPreviewPage } from './GroupPreviewPage'

const { resolve, dispatch } = vi.hoisted(() => ({ resolve: vi.fn(), dispatch: vi.fn() }))

vi.mock('react-redux', () => ({
  useDispatch: () => dispatch,
  useSelector: (select) => select({
    groupSelection: { selectedFriendIds: ['friend-1'], selectedGroupName: 'Tea Circle' },
    friendsDirectory: { acceptedFriends: [{ id: 'friend-1', name: 'Riya', profile_image: '/riya.jpg' }] },
    auth: { user: { id: 'me', name: 'Aman', profile_image: '/aman.jpg' } },
  }),
}))

vi.mock('../services/api', () => ({
  groupsApi: { resolve },
  getApiError: (error, fallback) => ({ message: error?.message ?? fallback }),
}))

vi.mock('../layouts/DashboardLayout', () => ({
  DashboardLayout: ({ children }) => <main>{children}</main>,
}))

function LocationPath() {
  return <output data-testid="location">{useLocation().pathname}</output>
}

const preview = {
  group_id: null,
  name: 'Tea Circle',
  participants: [
    { id: 'me', name: 'Aman', profile_image: '/aman.jpg' },
    { id: 'friend-1', name: 'Riya', profile_image: '/riya.jpg' },
  ],
  first_payer: null,
  lifecycle_status: null,
  resolution_status: 'NEW',
  rotation: { status: 'uninitialized', initialized: false, data: null },
}

describe('GroupPreviewPage automatic payer selection', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    resolve.mockResolvedValueOnce(preview).mockResolvedValueOnce({
      ...preview,
      group_id: 'group-1',
      first_payer: { id: 'friend-1', name: 'Riya', profile_image: '/riya.jpg' },
      resolution_status: 'CREATED',
      rotation: { status: 'initialized', initialized: true, data: { version: 1 } },
    })
  })

  it('previews without a payer control and creates without sending a payer id', async () => {
    render(<MemoryRouter initialEntries={['/groups/preview']}><GroupPreviewPage /><LocationPath /></MemoryRouter>)

    expect(await screen.findByText('First payer is selected automatically')).toBeInTheDocument()
    expect(screen.queryByRole('radio')).not.toBeInTheDocument()
    expect(resolve).toHaveBeenNthCalledWith(1, ['me', 'friend-1'], expect.objectContaining({ groupName: 'Tea Circle' }))

    fireEvent.click(screen.getByRole('button', { name: 'Create Group' }))
    await waitFor(() => expect(resolve).toHaveBeenNthCalledWith(2, ['me', 'friend-1'], { create: true, groupName: 'Tea Circle' }))
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/groups/group-1'))
  })

  it('shows a loading state while participant resolution is pending', () => {
    resolve.mockReturnValueOnce(new Promise(() => {}))
    render(<MemoryRouter><GroupPreviewPage /></MemoryRouter>)
    expect(screen.getByRole('status')).toHaveTextContent('Checking this participant combination')
  })

  it('disables the create action while the request is processing', async () => {
    let finishCreate
    resolve.mockReset()
    resolve.mockResolvedValueOnce(preview).mockImplementationOnce(() => new Promise((resolveRequest) => {
      finishCreate = resolveRequest
    }))
    render(<MemoryRouter><GroupPreviewPage /></MemoryRouter>)

    const createButton = await screen.findByRole('button', { name: 'Create Group' })
    fireEvent.click(createButton)
    expect(await screen.findByRole('button', { name: 'Creating…' })).toBeDisabled()
    expect(resolve).toHaveBeenCalledTimes(2)
    finishCreate({ ...preview, group_id: 'group-1', resolution_status: 'CREATED' })
  })
})
