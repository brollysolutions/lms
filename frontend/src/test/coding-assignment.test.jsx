import { beforeEach, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { ToastProvider } from '../components/ui';
import { api, allPages } from '../api/client';
import Workspace from '../pages/coding/Workspace';
import AssignmentEditor from '../pages/assignments/AssignmentEditor';

vi.mock('../api/client', () => ({api: {get: vi.fn(), post: vi.fn(), put: vi.fn()}, allPages: vi.fn(), errorText: () => 'Runner unavailable. Try again.'}));
vi.mock('../components/CodeEditor', () => ({default: ({value, onChange, readOnly}) => <textarea aria-label="Python code editor" value={value} readOnly={readOnly} onChange={e=>onChange(e.target.value)}/>}));

beforeEach(() => {
  vi.resetAllMocks();
  sessionStorage.clear();
  HTMLDialogElement.prototype.showModal = function(){this.open=true;};
});

function workspace(count=1, passed=false) {
  api.get.mockImplementation(url => Promise.resolve({data: url.startsWith('/submissions/') ? {
    id: 7, assignment: 2, status: 'in_progress', attempt: 1, expires_at: new Date(Date.now()+600000).toISOString(),
    responses: Array.from({length:count},(_,i)=>({question:3+i,answer:passed&&i===0?'print(1)':'',question_completed:passed&&i===0})),
  } : {id: 2, title: 'Salary task', questions: Array.from({length:count},(_,i)=>({id: 3+i, type: 'coding', title: i?`Question ${i+1}`:'Increase salaries', prompt: i?'Print the number.':'Add 10%.',
    difficulty: 'easy', marks: 10, starter_code: i?'# Second question':'# Write code', examples: [{input: 'Asha 20000', expected_output: 'Asha 22000.00'}]}))}}));
  render(<ToastProvider><MemoryRouter initialEntries={['/workspace/7']}><Routes>
    <Route path="/workspace/:id" element={<Workspace/>}/>
    <Route path="/submissions/:id" element={<p>Completed submission page</p>}/>
  </Routes></MemoryRouter></ToastProvider>);
}

it('offers written assessments without coding or debugging question types', async () => {
  allPages.mockImplementation(url => Promise.resolve(url==='/courses/'?[{id:1,title:'Python'}]:[]));
  api.post.mockResolvedValue({data:{id:2}});
  render(<ToastProvider><MemoryRouter initialEntries={['/assignments/new']}><Routes>
    <Route path="/assignments/new" element={<AssignmentEditor/>}/>
    <Route path="/assignments/:id" element={<p>Draft preview</p>}/>
  </Routes></MemoryRouter></ToastProvider>);

  expect((await screen.findByLabelText('Question type')).value).toBe('short_answer');
  expect(screen.queryByRole('option', {name:'Python coding'})).toBeNull();
  expect(screen.queryByRole('option', {name:'Debugging'})).toBeNull();
  fireEvent.change(screen.getByLabelText('Assignment title'), {target:{value:'Written assessment'}});
  fireEvent.change(screen.getByLabelText('Course'), {target:{value:'1'}});
  fireEvent.change(screen.getByLabelText('Title', {exact:true}), {target:{value:'Define a variable'}});
  fireEvent.change(screen.getByLabelText('Problem statement'), {target:{value:'Explain what a variable is.'}});
  fireEvent.change(screen.getByLabelText('Evaluation rubric'), {target:{value:'Award marks for a clear definition.'}});
  fireEvent.click(screen.getByRole('button', {name:'Save draft & preview'}));
  await screen.findByText('Draft preview');
  expect(api.post.mock.calls[0][1].questions[0]).toMatchObject({type:'short_answer',test_cases:[]});
});

it('keeps mismatches editable and completes only after a successful server check', async () => {
  api.post.mockResolvedValueOnce({data:{completed:false,results:[{accepted:false,status:'Wrong Answer',stdout:'Asha 20000',expected_output:'Asha 22000.00'}]}})
    .mockResolvedValueOnce({data:{completed:true,submission:{id:7},results:[]}});
  workspace();
  const editor=await screen.findByLabelText('Python code editor');
  fireEvent.change(editor,{target:{value:'print("Asha 20000")'}});
  fireEvent.click(screen.getByRole('button',{name:'Check & complete'}));
  await screen.findByText(/Task not complete yet/);
  expect(screen.getByText('Your output')).toBeTruthy();
  expect(editor.readOnly).toBe(false);
  fireEvent.change(editor,{target:{value:'print("Asha 22000.00")'}});
  expect(screen.queryByText('Wrong Answer')).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Check & complete'}));
  await screen.findByText('Completed submission page');
  expect(api.post).toHaveBeenLastCalledWith('/submissions/7/check-complete/',{question_id:3,answers:{3:'print("Asha 22000.00")'}});
  expect(sessionStorage.getItem('sf-answers-7')).toBeNull();
});

it('prevents duplicate completion and preserves the draft if the runner fails', async () => {
  let reject;
  api.post.mockImplementation(()=>new Promise((resolve,fail)=>{reject=fail;}));
  workspace();
  const editor=await screen.findByLabelText('Python code editor');
  fireEvent.change(editor,{target:{value:'print(1)'}});
  const check=screen.getByRole('button',{name:'Check & complete'});
  fireEvent.click(check);
  expect(check.disabled).toBe(true);
  expect(editor.readOnly).toBe(true);
  fireEvent.click(check);
  expect(api.post).toHaveBeenCalledTimes(1);
  reject(new Error('Runner unavailable'));
  await screen.findByText('Runner unavailable. Try again.');
  expect(editor.readOnly).toBe(false);
  expect(JSON.parse(sessionStorage.getItem('sf-answers-7'))['3']).toBe('print(1)');
});

it('distinguishes custom execution from expected-output checks', async () => {
  api.post.mockResolvedValue({data:{results:[{accepted:true,status:'Accepted',stdout:'anything'}]}});
  workspace();
  await screen.findByLabelText('Python code editor');
  fireEvent.click(screen.getByRole('button',{name:'Run custom input'}));
  await screen.findByText('Executed');
  expect(screen.getByText('Custom input runs do not check the expected output or complete the task.')).toBeTruthy();
  expect(api.post.mock.calls[0][0]).toBe('/code/run/');
  expect(screen.getByRole('button',{name:'Check & complete'}).disabled).toBe(false);
});

it('checks one question at a time and completes only after the last question passes', async () => {
  api.post.mockResolvedValueOnce({data:{completed:false,question_completed:true,results:[],submission:{responses:[
    {question:3,question_completed:true},{question:4,question_completed:false}
  ]}}}).mockResolvedValueOnce({data:{completed:true,question_completed:true,results:[],submission:{id:7}}});
  workspace(2);
  const editor=await screen.findByLabelText('Python code editor');
  fireEvent.change(editor,{target:{value:'print(1)'}});
  fireEvent.click(screen.getByRole('button',{name:'Check question'}));
  await screen.findByText(/Question complete. Choose Next/);
  expect(screen.queryByText('Completed submission page')).toBeNull();
  expect(screen.getByRole('button',{name:'Question 1 completed'})).toBeTruthy();
  expect(screen.getByRole('button',{name:'Question completed'}).disabled).toBe(true);
  fireEvent.click(screen.getByRole('button',{name:'Next'}));
  expect(editor.value).toBe('# Second question');
  fireEvent.change(editor,{target:{value:'print(2)'}});
  fireEvent.click(screen.getByRole('button',{name:'Previous'}));
  expect(editor.value).toBe('print(1)');
  fireEvent.click(screen.getByRole('button',{name:'Next'}));
  fireEvent.click(screen.getByRole('button',{name:'Check question'}));
  await screen.findByText('Completed submission page');
  expect(api.post.mock.calls[0][1].question_id).toBe(3);
  expect(api.post.mock.calls[1][1]).toEqual({question_id:4,answers:{3:'print(1)',4:'print(2)'}});
});

it('restores checked progress and requires another check after editing a passed answer', async () => {
  workspace(2,true);
  const editor=await screen.findByLabelText('Python code editor');
  expect(screen.getByRole('button',{name:'Question 1 completed'})).toBeTruthy();
  expect(screen.getByRole('button',{name:'Question completed'}).disabled).toBe(true);
  fireEvent.change(editor,{target:{value:'print(0)'}});
  expect(screen.queryByRole('button',{name:'Question 1 completed'})).toBeNull();
  expect(screen.getByRole('button',{name:'Check question'}).disabled).toBe(false);
});
