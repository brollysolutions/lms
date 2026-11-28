import { test, expect } from 'vitest';
import { render, screen, fireEvent, waitFor, configure } from '@testing-library/react';
import App from '../App';
import { appPath } from '../utils/paths';

// Opt-in only: targets the isolated database created by the documented E2E fixture.
// No mocks replace HTTP requests. Provider calls are covered by backend contract tests.
test.skipIf(!process.env.SKILLFORGE_E2E)('trainer and student classroom navigation through the live API',async()=>{
  configure({asyncUtilTimeout:15000});
  const credentials=JSON.parse(process.env.SF_E2E_CREDENTIALS);
  const suffix=Date.now().toString();
  const course=`Python Foundations ${suffix}`;
  const studentEmail=`learner-${suffix}@browser.test`;
  window.history.replaceState({},'', appPath('login'));
  HTMLDialogElement.prototype.showModal=function(){this.open=true;};
  global.ResizeObserver=class { observe(){} unobserve(){} disconnect(){} };
  render(<App/>);
  async function click(name){fireEvent.click(await screen.findByRole('button',{name,exact:true}));}
  async function fill(label,value){fireEvent.change(await screen.findByLabelText(label,{exact:true}),{target:{value}});}
  async function login(email){await fill('Email address',email);await click('Open my workspace');await screen.findByRole('heading',{name:/Welcome back,/},{timeout:15000});}
  await login(credentials.trainer);
  fireEvent.click(screen.getByRole('link',{name:'Students',exact:true}));
  await click('Add student');await fill('Student name',`Learner ${suffix}`);await fill('Personal email',studentEmail);await click('Grant access');
  await screen.findByText('Access granted. The student can now sign in with their email.',{exact:true});
  fireEvent.click(screen.getByRole('link',{name:'Courses',exact:true}));
  await click('New course');await fill('Title',course);await fill('Description','Python course created by the integration test.');await click('Save course');
  await screen.findByRole('heading',{name:course});
  fireEvent.click(screen.getByRole('link',{name:'Study materials',exact:true}));
  await click('Add material');await click('Write notes');await fill('Material title',`Functions ${suffix}`);
  const courseSelect=screen.getByLabelText('Course',{exact:true});
  await waitFor(()=>expect([...courseSelect.options].some(o=>o.text===course)).toBe(true));
  const courseId=[...courseSelect.options].find(o=>o.text===course).value;
  fireEvent.change(courseSelect,{target:{value:courseId}});
  await fill('Class notes','Python functions use def and return values to their callers.');
  await click('Save material');await screen.findByText(`Functions ${suffix}`,{exact:true});
  expect(screen.queryByRole('link',{name:'Assignments',exact:true})).toBeNull();
  expect(screen.queryByRole('link',{name:'Submissions',exact:true})).toBeNull();
  fireEvent.click(screen.getByRole('link',{name:'Class recordings',exact:true}));
  await screen.findByRole('heading',{name:'Class recordings'});
  await click('Sign out');await login(studentEmail);
  expect(screen.queryByRole('link',{name:'My assignments',exact:true})).toBeNull();
  expect(screen.queryByRole('link',{name:'My submissions',exact:true})).toBeNull();
  fireEvent.click(screen.getByRole('link',{name:'My classroom',exact:true}));
  await screen.findByRole('heading',{name:'My classroom'});
  fireEvent.click(screen.getByRole('link',{name:'Profile',exact:true}));
  expect(await screen.findByRole('heading',{name:'My profile'})).toBeTruthy();
  expect(screen.queryByLabelText('Current password')).toBeNull();
},120000);
