import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import userEvent from '@testing-library/user-event'
import { api } from '@/lib/api'
import FeedPage from './FeedPage'
vi.mock('@/lib/auth',()=>({useMocks:false}))
vi.mock('@/stores/auth',()=>({useAuthStatus:()=> 'authenticated',useAuthStore:()=> 'alice'}))
beforeEach(()=>{vi.spyOn(api,'get').mockResolvedValue([])})
afterEach(()=>{vi.restoreAllMocks();vi.unstubAllGlobals()})
it('uploads an image, binds its ID to a post and renders the shared URL',async()=>{
  const listeners: Record<string, ((e?: unknown) => void)[]> = {}
  const uploadListeners: Record<string, ((e?: unknown) => void)[]> = {}
  const request = {
    open: vi.fn(), withCredentials: false, status: 200,
    responseText: JSON.stringify({id:9,url:'/api/media/9'}),
    upload: { addEventListener: (name: string, fn: (e?: unknown) => void) => { (uploadListeners[name] ??= []).push(fn) } },
    addEventListener: (name: string, fn: (e?: unknown) => void) => { (listeners[name] ??= []).push(fn) },
    send: vi.fn(() => { uploadListeners.progress?.forEach((fn)=>fn({lengthComputable:true,loaded:1,total:2})); listeners.load?.forEach((fn)=>fn()) }),
  } as unknown as XMLHttpRequest
  vi.stubGlobal('XMLHttpRequest', vi.fn(function(){ return request }))
  const post=vi.spyOn(api,'post').mockResolvedValue({id:1,author_username:'alice',body:'Hello',media:[{id:9,url:'/api/media/9',content_type:'image/png'}]})
  render(<MemoryRouter><FeedPage/></MemoryRouter>)
  await userEvent.type(screen.getByLabelText('Write a post'),'Hello')
  await userEvent.upload(screen.getByLabelText('Add an image (optional)'),new File(['png'],'post.png',{type:'image/png'}))
  await userEvent.click(screen.getByRole('button',{name:'Post'}))
  expect(await screen.findByRole('img',{name:'Image posted by alice'})).toHaveAttribute('src','/api/media/9')
  expect(post).toHaveBeenCalledWith('/posts',{body:'Hello',media_ids:[9]})
})
it('shows upload errors without creating a post',async()=>{
  const listeners: Record<string, ((e?: unknown) => void)[]> = {}
  const request = {
    open: vi.fn(), withCredentials: false, status: 400,
    responseText: JSON.stringify({error:{message:'Image too large.'}}),
    upload: { addEventListener: vi.fn() },
    addEventListener: (name: string, fn: (e?: unknown) => void) => { (listeners[name] ??= []).push(fn) },
    send: vi.fn(() => listeners.load?.forEach((fn)=>fn())),
  } as unknown as XMLHttpRequest
  vi.stubGlobal('XMLHttpRequest', vi.fn(function(){ return request }))
  const post=vi.spyOn(api,'post')
  render(<MemoryRouter><FeedPage/></MemoryRouter>)
  await userEvent.upload(screen.getByLabelText('Add an image (optional)'),new File(['png'],'post.png',{type:'image/png'}))
  await userEvent.click(screen.getByRole('button',{name:'Post'}))
  expect(await screen.findByText('Image too large.')).toBeInTheDocument()
  expect(post).not.toHaveBeenCalled()
})
it('deletes an own post from the feed',async()=>{
  vi.mocked(api.get).mockResolvedValue([{id:3,author_username:'alice',body:'Mine'}])
  const del=vi.spyOn(api,'delete').mockResolvedValue(undefined as never)
  vi.spyOn(window,'confirm').mockReturnValue(true)
  render(<MemoryRouter><FeedPage/></MemoryRouter>)
  await userEvent.click(await screen.findByRole('button',{name:'Delete'}))
  expect(del).toHaveBeenCalledWith('/posts/3')
  expect(screen.queryByText('Mine')).not.toBeInTheDocument()
})
it('does not show Delete on posts from other users',async()=>{
  vi.mocked(api.get).mockResolvedValue([{id:4,author_username:'bob',body:'Not mine'}])
  render(<MemoryRouter><FeedPage/></MemoryRouter>)
  expect(await screen.findByText('Not mine')).toBeInTheDocument()
  expect(screen.queryByRole('button',{name:'Delete'})).not.toBeInTheDocument()
})
