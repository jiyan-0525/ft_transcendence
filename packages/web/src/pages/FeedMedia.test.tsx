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
  vi.stubGlobal('fetch',vi.fn().mockResolvedValue({ok:true,json:async()=>({id:9,url:'/api/media/9'})}))
  const post=vi.spyOn(api,'post').mockResolvedValue({id:1,author_username:'alice',body:'Hello',media:[{id:9,url:'/api/media/9',content_type:'image/png'}]})
  render(<MemoryRouter><FeedPage/></MemoryRouter>)
  await userEvent.type(screen.getByLabelText('Write a post'),'Hello')
  await userEvent.upload(screen.getByLabelText('Add an image (optional)'),new File(['png'],'post.png',{type:'image/png'}))
  await userEvent.click(screen.getByRole('button',{name:'Post'}))
  expect(await screen.findByRole('img',{name:'Image posted by alice'})).toHaveAttribute('src','/api/media/9')
  expect(post).toHaveBeenCalledWith('/posts',{body:'Hello',media_ids:[9]})
})
it('shows upload errors without creating a post',async()=>{
  vi.stubGlobal('fetch',vi.fn().mockResolvedValue({ok:false,json:async()=>({error:{message:'Image too large.'}})}))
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
