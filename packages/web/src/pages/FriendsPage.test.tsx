import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { api } from '@/lib/api'
import FriendsPage from './FriendsPage'

beforeEach(()=>{
  vi.spyOn(api,'get').mockImplementation(async(path)=>path==='/friends'
    ? [{user_id:3,username:'carol',since:'2026-01-01T00:00:00Z'}]
    : {incoming:[{id:7,requester_id:2,requester_username:'bob',addressee_id:1,addressee_username:'alice',status:'PENDING'}],outgoing:[]})
})
afterEach(()=>vi.restoreAllMocks())
it('lists requests and friends, and calls accept and remove with the correct IDs',async()=>{
  const post=vi.spyOn(api,'post').mockResolvedValue({})
  const remove=vi.spyOn(api,'delete').mockResolvedValue(undefined)
  render(<MemoryRouter><FriendsPage/></MemoryRouter>)
  expect(await screen.findByText('bob')).toBeInTheDocument()
  expect(screen.getByText('carol')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button',{name:'Accept'}))
  expect(post).toHaveBeenCalledWith('/friends/requests/7/accept')
  await userEvent.click(screen.getByRole('button',{name:'Remove'}))
  expect(remove).toHaveBeenCalledWith('/friends/3')
})
it('sends a request by user ID and exposes backend conflict messages',async()=>{
  const post=vi.spyOn(api,'post').mockRejectedValue(new Error('You are already friends.'))
  render(<MemoryRouter><FriendsPage/></MemoryRouter>)
  await screen.findByText('bob')
  await userEvent.type(screen.getByLabelText('Username or user ID'),'3')
  await userEvent.click(screen.getByRole('button',{name:'Send request'}))
  expect(await screen.findByText('You are already friends.')).toBeInTheDocument()
  expect(post).toHaveBeenCalledWith('/friends/requests',{user_id:3})
})
it('rejects only the selected incoming request',async()=>{
  const post=vi.spyOn(api,'post').mockResolvedValue({})
  render(<MemoryRouter><FriendsPage/></MemoryRouter>)
  await userEvent.click(await screen.findByRole('button',{name:'Reject'}))
  expect(post).toHaveBeenCalledWith('/friends/requests/7/reject')
})


it('accepts a username in a text field and resolves it before sending',async()=>{
  const original=vi.mocked(api.get).getMockImplementation()!
  vi.mocked(api.get).mockImplementation(async <T,>(path:string,options?: Parameters<typeof api.get>[1]) =>
    path.startsWith('/users/by-username/') ? {id:5} as T : original(path,options) as Promise<T>)
  const post=vi.spyOn(api,'post').mockResolvedValue({})
  render(<MemoryRouter><FriendsPage/></MemoryRouter>)
  await screen.findByText('bob')
  const input=screen.getByLabelText('Username or user ID')
  expect(input).toHaveAttribute('type','text')
  await userEvent.click(input)
  await userEvent.type(input,'Julie123')
  expect(input).toHaveValue('Julie123')
  expect(screen.getByRole('button',{name:'Send request'})).toBeEnabled()
  await userEvent.click(screen.getByRole('button',{name:'Send request'}))
  expect(await screen.findByText('Friend request sent.')).toBeInTheDocument()
  expect(api.get).toHaveBeenCalledWith('/users/by-username/Julie123')
  expect(post).toHaveBeenCalledWith('/friends/requests',{user_id:5})
  expect(input).toHaveValue('')
  expect(screen.getByRole('button',{name:'Send request'})).toBeDisabled()
})

it('adds a friend using a public ID without treating it as a username',async()=>{
  const post=vi.spyOn(api,'post').mockResolvedValue({})
  render(<MemoryRouter><FriendsPage/></MemoryRouter>)
  await screen.findByText('bob')
  await userEvent.type(screen.getByLabelText('Username or user ID'),'sn-1234567890abcdef')
  await userEvent.click(screen.getByRole('button',{name:'Send request'}))
  expect(await screen.findByText('Friend request sent.')).toBeInTheDocument()
  expect(post).toHaveBeenCalledWith('/friends/requests',{public_id:'SN-1234567890ABCDEF'})
})

it('keeps rejected outgoing requests visible and allows a retry',async()=>{
  vi.mocked(api.get).mockImplementation(async <T,>(path:string)=> (path==='/friends'?[]:{incoming:[],outgoing:[{
    id:9,requester_id:1,requester_username:'alice',addressee_id:2,addressee_username:'bob',
    addressee_public_id:'SN-1234567890ABCDEF',status:'REJECTED',
  }]}) as T)
  const post=vi.spyOn(api,'post').mockResolvedValue({})
  render(<MemoryRouter><FriendsPage/></MemoryRouter>)
  expect(await screen.findByText('Rejected')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button',{name:'Send again'}))
  expect(post).toHaveBeenCalledWith('/friends/requests',{public_id:'SN-1234567890ABCDEF'})
})

it('links a friend to their profile and opens Chat using the existing conversation API',async()=>{
  const { useChatStore } = await import('@/stores/chat')
  useChatStore.getState().close()
  const post=vi.spyOn(api,'post').mockResolvedValue({id:42})
  render(<MemoryRouter><FriendsPage/></MemoryRouter>)
  expect(await screen.findByRole('link',{name:'carol'})).toHaveAttribute('href','/profile/carol')
  await userEvent.click(screen.getByRole('button',{name:'Chat'}))
  expect(post).toHaveBeenCalledWith('/conversations',{user_id:3})
  expect(useChatStore.getState()).toMatchObject({open:true,conversationId:'42'})
  useChatStore.getState().close()
})
