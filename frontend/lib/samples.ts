import type { Project } from "./review";

export const samples: Project[] = ([
  {
    id:"northstar", name:"Northstar Studio", client:"Website redesign", tone:"green",
    versions:[
      {
        source:"Hi! We’d like a modern website for Northstar Studio with a Home page, a Work page, and a Contact page. Please add a contact form. We’ll provide the photography. We’d ideally launch by the end of the month.",
        items:[
          {id:"pages",title:"Core pages",detail:"Home, Work and Contact pages.",status:"confirmed",quote:"a Home page, a Work page, and a Contact page"},
          {id:"form",title:"Contact form",detail:"Add a contact form.",status:"confirmed",quote:"Please add a contact form"},
          {id:"photos",title:"Photography ownership",deliverable:false,detail:"Northstar Studio will supply photography.",status:"confirmed",quote:"We’ll provide the photography"},
          {id:"style",title:"Visual direction",detail:"“Modern” could describe several visual styles.",status:"unclear",quote:"a modern website",question:"Could you share two or three websites that capture the visual style you want?"},
          {id:"launch",title:"Launch date",deliverable:false,detail:"The launch is expressed as a preference. Confirm the exact date.",status:"unclear",quote:"We’d ideally launch by the end of the month",question:"What exact date should we plan to launch, and is that deadline fixed?"},
          {id:"copy",title:"Website copy",detail:"Who writes and approves the copy?",status:"missing",question:"Who will write and approve the final website copy?"}
        ]
      },
      {
        source:"Quick update for Northstar Studio! Please build a Home page, a Work page, an About page, and a Contact page. We’ll use a booking link in place of the contact form. Please also add a newsletter signup. We’ll provide the photography. Launch on 28 January 2027. We’d still like it to feel modern.",
        items:[
          {id:"pages",title:"Core pages",detail:"Home, Work, About and Contact pages.",status:"confirmed",quote:"a Home page, a Work page, an About page, and a Contact page"},
          {id:"booking",title:"Booking link",detail:"Use a booking link in place of the contact form.",status:"confirmed",quote:"We’ll use a booking link in place of the contact form"},
          {id:"newsletter",title:"Newsletter signup",detail:"Include a newsletter signup.",status:"confirmed",quote:"Please also add a newsletter signup"},
          {id:"photos",title:"Photography ownership",deliverable:false,detail:"Northstar Studio will supply photography.",status:"confirmed",quote:"We’ll provide the photography"},
          {id:"style",title:"Visual direction",detail:"“Modern” could describe several visual styles.",status:"unclear",quote:"feel modern",question:"Could you share two or three websites that capture the visual style you want?"},
          {id:"launch",title:"Launch date",deliverable:false,detail:"Launch on 28 January 2027.",status:"confirmed",quote:"Launch on 28 January 2027"},
          {id:"copy",title:"Website copy",detail:"Who writes and approves the copy?",status:"missing",question:"Who will write and approve the final website copy?"}
        ]
      }
    ]
  },
  {
    id:"morrow",name:"Morrow Coffee",client:"Online menu",tone:"amber",
    versions:[{
      source:"We need an online menu with sections for coffee, teas and pastries. We'll send the menu copy and prices. Please include our opening hours and address.",
      items:[
        {id:"menu",title:"Online menu",detail:"Show coffee, teas and pastries in separate sections.",status:"confirmed",quote:"an online menu with sections for coffee, teas and pastries"},
        {id:"content",title:"Menu content",deliverable:false,detail:"Morrow Coffee will provide the copy and prices.",status:"confirmed",quote:"We'll send the menu copy and prices"},
        {id:"location",title:"Store information",detail:"Include the opening hours and address.",status:"confirmed",quote:"include our opening hours and address"},
        {id:"date",title:"Launch date",deliverable:false,detail:"A launch date still needs to be agreed.",status:"missing",question:"When should the online menu go live?"}
      ]
    }]
  },
  {
    id:"forma",name:"Forma Collective",client:"Portfolio landing page",tone:"lav",
    versions:[{
      source:"Please create a single portfolio landing page with a short introduction and three case studies. We'll supply all final copy, images and brand guidelines. Publish by 18 February 2027. We'll sign off once the three case studies and introduction are live.",
      items:[
        {id:"scope",title:"Portfolio landing page",detail:"One landing page with an introduction and three case studies.",status:"confirmed",quote:"a single portfolio landing page with a short introduction and three case studies"},
        {id:"copy",title:"Content ownership",deliverable:false,detail:"Forma will supply final copy, images and guidelines.",status:"confirmed",quote:"We'll supply all final copy, images and brand guidelines"},
        {id:"date",title:"Launch date",deliverable:false,detail:"Publish by 18 February 2027.",status:"confirmed",quote:"Publish by 18 February 2027"},
        {id:"signoff",title:"Acceptance criteria",deliverable:false,detail:"The client signs off when all three case studies and the introduction are live.",status:"confirmed",quote:"We'll sign off once the three case studies and introduction are live"}
      ]
    }]
  }
] satisfies Omit<Project, "isDemo" | "updated">[]).map(project => ({...project,isDemo:true,updated:"Sample project"}));

