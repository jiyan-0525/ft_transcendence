import { beforeEach, afterEach, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import { api } from '@/lib/api'
import { useAuthStore } from '@/stores/auth'
import ProfilePage from './ProfilePage'
import ProfileEditPage from './ProfileEditPage'

const profile={id:1,public_id:'SN-1234567890ABCDEF',username:'alice',avatar_url:null,bio:'I like music.',created_at:'2026-01-01T00:00:00Z',is_me:true}
beforeEach(()=>{
  useAuthStore.setState({status:'authenticated',user:{id:1,username:'alice',email:'alice@example.com',role:'USER',isActive:true,createdAt:new Date()}})
  vi.spyOn(api,'get').mockResolvedValue(profile)
})
afterEach(()=>{vi.restoreAllMocks();vi.unstubAllGlobals()})
function show(edit=false){
  render(<MemoryRouter initialEntries={[edit?'/profile/alice/edit':'/profile/alice']}><Routes>
    <Route path="/profile/:username" element={<ProfilePage/>}/>
    <Route path="/profile/:username/edit" element={<ProfileEditPage/>}/>
  </Routes></MemoryRouter>)
}

it('opens a read-only profile first and only edits through the edit link',async()=>{
  show()
  expect(await screen.findByText('I like music.')).toBeInTheDocument()
  expect(screen.getByText(/Member since/)).toBeInTheDocument()
  expect(screen.queryByLabelText('Choose an avatar')).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('link',{name:'Edit profile'}))
  expect(await screen.findByLabelText('Choose an avatar')).toBeInTheDocument()
})

it('uploads then binds an avatar and synchronizes account state',async()=>{
  vi.stubGlobal('URL', { ...URL, createObjectURL: vi.fn(() => 'blob:preview'), revokeObjectURL: vi.fn() })
  const listeners: Record<string, ((e?: unknown) => void)[]> = {}
  const uploadListeners: Record<string, ((e?: unknown) => void)[]> = {}
  const request = {
    open: vi.fn(),
    withCredentials: false,
    status: 200,
    responseText: JSON.stringify({id:17,url:'/api/media/17'}),
    upload: { addEventListener: (name: string, fn: (e?: unknown) => void) => { (uploadListeners[name] ??= []).push(fn) } },
    addEventListener: (name: string, fn: (e?: unknown) => void) => { (listeners[name] ??= []).push(fn) },
    send: vi.fn(() => {
      uploadListeners.progress?.forEach((fn)=>fn({lengthComputable:true,loaded:5,total:10}))
      listeners.load?.forEach((fn)=>fn())
    }),
  } as unknown as XMLHttpRequest
  vi.stubGlobal('XMLHttpRequest', vi.fn(function(){ return request }))
  const put=vi.spyOn(api,'put').mockResolvedValue({...profile,avatar_url:'/api/media/17'})
  show(true)
  const file=new File(['image bytes'],'avatar.png',{type:'image/png'})
  await userEvent.upload(await screen.findByLabelText('Choose an avatar'),file)
  expect(screen.getByAltText('Selected avatar preview')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button',{name:'Upload avatar'}))
  await waitFor(()=>expect(put).toHaveBeenCalledWith('/users/me/avatar',{media_id:17}))
  expect(await screen.findByText('Avatar saved.')).toBeInTheDocument()
  expect(useAuthStore.getState().user?.avatarUrl).toBe('/api/media/17')
  expect((request as unknown as {send: ReturnType<typeof vi.fn>}).send).toHaveBeenCalled()
  vi.spyOn(api,'delete').mockResolvedValue(profile)
  await userEvent.click(screen.getByRole('button',{name:'Use default avatar'}))
  expect(await screen.findByText('Default avatar restored.')).toBeInTheDocument()
  expect(useAuthStore.getState().user?.avatarUrl).toBeNull()
})

it('does not expose edit controls on another account',async()=>{
  vi.mocked(api.get).mockResolvedValue({...profile,id:2,is_me:false})
  show(true)
  expect(await screen.findByText('You can only edit your own profile.')).toBeInTheDocument()
  expect(screen.queryByLabelText('Choose an avatar')).not.toBeInTheDocument()
})

it('saves the biography',async()=>{
  const patch=vi.spyOn(api,'patch').mockResolvedValue({...profile,bio:'New bio'})
  show(true)
  const input=await screen.findByLabelText('Bio')
  await userEvent.clear(input)
  await userEvent.type(input,'New bio')
  await userEvent.click(screen.getByRole('button',{name:'Save profile'}))
  expect(await screen.findByText('Profile saved.')).toBeInTheDocument()
  expect(patch).toHaveBeenCalledWith('/users/me',{bio:'New bio'})
})

it('does not bind an image after an upload error',async()=>{
  vi.stubGlobal('URL', { ...URL, createObjectURL: vi.fn(() => 'blob:preview'), revokeObjectURL: vi.fn() })
  const listeners: Record<string, ((e?: unknown) => void)[]> = {}
  const request = {
    open: vi.fn(),
    withCredentials: false,
    status: 400,
    responseText: JSON.stringify({error:{message:'Image too large.'}}),
    upload: { addEventListener: vi.fn() },
    addEventListener: (name: string, fn: (e?: unknown) => void) => { (listeners[name] ??= []).push(fn) },
    send: vi.fn(() => listeners.load?.forEach((fn)=>fn())),
  } as unknown as XMLHttpRequest
  vi.stubGlobal('XMLHttpRequest', vi.fn(function(){ return request }))
  const put=vi.spyOn(api,'put')
  show(true)
  await userEvent.upload(await screen.findByLabelText('Choose an avatar'),new File(['x'],'a.png',{type:'image/png'}))
  await userEvent.click(screen.getByRole('button',{name:'Upload avatar'}))
  expect(await screen.findByText('Image too large.')).toBeInTheDocument()
  expect(put).not.toHaveBeenCalled()
})


it('displays and copies the stable public user ID',async()=>{
  const writeText=vi.fn().mockResolvedValue(undefined)
  vi.stubGlobal('navigator',{...navigator,clipboard:{writeText}})
  show()
  expect(await screen.findByText('SN-1234567890ABCDEF')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button',{name:'Copy user ID'}))
  expect(writeText).toHaveBeenCalledWith('SN-1234567890ABCDEF')
  expect(await screen.findByText('Copied.')).toBeInTheDocument()
})

it('opens a friend profile with Chat and Remove while keeping edit private',async()=>{
  const { useChatStore } = await import('@/stores/chat')
  vi.mocked(api.get).mockImplementation(async <T,>(path:string)=>
    (path==='/friends'?[{user_id:2}]:{...profile,id:2,is_me:false}) as T)
  const post=vi.spyOn(api,'post').mockResolvedValue({id:42})
  const remove=vi.spyOn(api,'delete').mockResolvedValue(undefined)
  show()
  await userEvent.click(await screen.findByRole('button',{name:'Chat'}))
  expect(post).toHaveBeenCalledWith('/conversations',{user_id:2})
  expect(useChatStore.getState()).toMatchObject({open:true,conversationId:'42'})
  expect(screen.queryByRole('link',{name:'Edit profile'})).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('button',{name:'Remove'}))
  expect(remove).toHaveBeenCalledWith('/friends/2')
  await waitFor(()=>expect(screen.queryByRole('button',{name:'Chat'})).not.toBeInTheDocument())
  expect(screen.getByText('I like music.')).toBeInTheDocument()
  useChatStore.getState().close()
})

it('keeps another user profile readable without granting friend actions',async()=>{
  vi.mocked(api.get).mockImplementation(async <T,>(path:string)=>
    (path==='/friends'?[]:{...profile,id:2,is_me:false}) as T)
  show()
  expect(await screen.findByText('I like music.')).toBeInTheDocument()
  expect(screen.queryByRole('button',{name:'Chat'})).not.toBeInTheDocument()
  expect(screen.queryByRole('button',{name:'Remove'})).not.toBeInTheDocument()
  expect(screen.queryByRole('link',{name:'Edit profile'})).not.toBeInTheDocument()
})
