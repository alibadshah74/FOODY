import aaravAvatar from '../assets/avatars/aarav.jpg'
import ishaAvatar from '../assets/avatars/isha.jpg'
import kabirAvatar from '../assets/avatars/kabir.jpg'
import meeraAvatar from '../assets/avatars/meera.jpg'
import rohanAvatar from '../assets/avatars/rohan.jpg'

export const currentUser = {
  id: 'aarav',
  name: 'Aarav Shah',
  firstName: 'Aarav',
  email: 'aarav.shah@example.com',
  avatar: aaravAvatar,
  status: 'Current payer · You',
}

export const dashboardStats = [
  {
    id: 'friends',
    label: 'Total Friends',
    value: '4',
    subtitle: 'Your food-loving circle',
  },
  {
    id: 'groups',
    label: 'Active Groups',
    value: '3',
    subtitle: 'Every circle, its own turn',
  },
  {
    id: 'payments',
    label: 'Total Payments',
    value: '24',
    subtitle: 'Treats shared so far',
  },
]

export const upNextTreat = {
  label: 'UP NEXT · THE CHAI CIRCLE',
  heading: "It's your turn to treat.",
  description: "Meera paid last. Bring the good company—we'll keep the turns fair.",
  groupSlug: 'the-chai-circle',
  user: currentUser,
}

export const activeGroups = [
  {
    id: 'chai-circle',
    slug: 'the-chai-circle',
    name: 'The Chai Circle',
    membersLabel: 'You, Meera, Kabir, Isha',
    memberIds: ['aarav', 'isha', 'kabir', 'meera'],
    rotationIds: ['aarav', 'isha', 'kabir', 'meera'],
    nextName: 'Aarav Shah',
    nextDisplay: 'Aarav (you)',
    nextAvatar: aaravAvatar,
    paymentCount: 12,
    paymentAmount: 1320,
    paymentDate: '4 Dec 2026',
    lastPayerId: 'meera',
    lastPaymentDate: 'Yesterday',
    paymentHistory: [
      { id: 'chai-payment-4', payerId: 'aarav', date: '4 Dec 2026', amount: '₹1,320', status: 'cancelled' },
      { id: 'chai-payment-5', payerId: 'aarav', date: '4 Dec 2026', amount: '₹1,320', status: 'failed' },
      { id: 'chai-payment-1', payerId: 'meera', date: '3 Dec 2026', amount: '₹1,240', status: 'confirmed' },
      { id: 'chai-payment-2', payerId: 'kabir', date: '28 Nov 2026', amount: '₹980', status: 'confirmed' },
      { id: 'chai-payment-3', payerId: 'isha', date: '21 Nov 2026', amount: '₹1,460', status: 'confirmed' },
      { id: 'chai-payment-6', payerId: 'aarav', date: '14 Nov 2026', amount: '₹1,180', status: 'confirmed' },
    ],
  },
  {
    id: 'snack-squad',
    slug: 'snack-squad',
    name: 'Snack Squad',
    membersLabel: 'You, Meera, Rohan',
    memberIds: ['aarav', 'meera', 'rohan'],
    rotationIds: ['rohan', 'aarav', 'meera'],
    nextName: 'Rohan',
    nextDisplay: 'Rohan',
    nextAvatar: rohanAvatar,
    paymentCount: 8,
    paymentAmount: 740,
    paymentDate: '1 Dec 2026',
    lastPayerId: 'rohan',
    lastPaymentDate: '2 days ago',
    paymentHistory: [
      { id: 'snack-payment-1', payerId: 'rohan', date: '1 Dec 2026', amount: '₹740', status: 'confirmed' },
    ],
  },
  {
    id: 'weekend-bites',
    slug: 'weekend-bites',
    name: 'Weekend Bites',
    membersLabel: 'You, Kabir, Isha',
    memberIds: ['aarav', 'isha', 'kabir'],
    rotationIds: ['isha', 'kabir', 'aarav'],
    nextName: 'Isha',
    nextDisplay: 'Isha',
    nextAvatar: ishaAvatar,
    paymentCount: 6,
    paymentAmount: 980,
    paymentDate: '30 Nov 2026',
    lastPayerId: 'isha',
    lastPaymentDate: '3 days ago',
    paymentHistory: [],
  },
]

export const recentPayments = [
  {
    id: 'pay-1',
    payer: 'Meera',
    title: 'Meera paid',
    group: 'The Chai Circle',
    date: 'Yesterday',
    amount: '₹240',
    avatar: meeraAvatar,
  },
  {
    id: 'pay-2',
    payer: 'Kabir',
    title: 'Kabir paid',
    group: 'The Chai Circle',
    date: '18 Feb',
    amount: '₹360',
    avatar: kabirAvatar,
  },
  {
    id: 'pay-3',
    payer: 'Rohan',
    title: 'Rohan paid',
    group: 'Snack Squad',
    date: '17 Feb',
    amount: '₹420',
    avatar: rohanAvatar,
  },
]

export const friendsList = [
  {
    id: 'isha',
    slug: 'isha-patel',
    name: 'Isha Patel',
    email: 'isha@example.com',
    sharedGroups: 2,
    circleNote: 'The Chai Circle · Weekend Bites',
    avatar: ishaAvatar,
  },
  {
    id: 'kabir',
    slug: 'kabir-khan',
    name: 'Kabir Khan',
    email: 'kabir@example.com',
    sharedGroups: 2,
    circleNote: 'The Chai Circle · Weekend Bites',
    avatar: kabirAvatar,
  },
  {
    id: 'meera',
    slug: 'meera-kapoor',
    name: 'Meera Kapoor',
    email: 'meera@example.com',
    sharedGroups: 2,
    circleNote: 'The Chai Circle · Snack Squad',
    avatar: meeraAvatar,
  },
  {
    id: 'rohan',
    slug: 'rohan-verma',
    name: 'Rohan Verma',
    email: 'rohan@example.com',
    sharedGroups: 1,
    circleNote: 'Snack Squad',
    avatar: rohanAvatar,
  },
]
