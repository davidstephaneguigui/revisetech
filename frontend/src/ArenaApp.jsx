import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import ArenaHeader from './ArenaHeader';
import StudentHub from './StudentHub';
import StudentNotebook from './StudentNotebook';
import ChapterDetail from './ChapterDetail';
import ActivityPlayer from './ActivityPlayer';

export default function ArenaApp() {
  return (
    <BrowserRouter basename="/eleve">
      {/* Le Header est là, visible sur toutes les pages */}
      <ArenaHeader userInitials="JD" /> 
      
      <Routes>
        <Route path="/" element={<StudentHub />} />
        <Route path="/classeur" element={<StudentNotebook />} />
        <Route path="/classeur/chapitre/:chapterId" element={<ChapterDetail />} />
        <Route path="/classeur/chapitre/:chapterId/activite/:activityId" element={<ActivityPlayer />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}